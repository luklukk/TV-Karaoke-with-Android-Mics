#include "../linux/core.h"
#include <openssl/evp.h>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <vector>

static void write_be32(uint8_t* p, uint32_t v) {
    p[0] = uint8_t((v >> 24) & 0xff);
    p[1] = uint8_t((v >> 16) & 0xff);
    p[2] = uint8_t((v >> 8) & 0xff);
    p[3] = uint8_t(v & 0xff);
}

static void write_be64(uint8_t* p, uint64_t v) {
    write_be32(p, uint32_t(v >> 32));
    write_be32(p + 4, uint32_t(v & 0xffffffffu));
}

static std::vector<uint8_t> make_packet(const uint8_t key[16], uint64_t stream_id,
                                        uint32_t seq, const std::vector<int16_t>& pcm,
                                        bool bad_offset = false) {
    const size_t frames = pcm.size();
    const size_t body = frames * 2;
    std::vector<uint8_t> pkt(roommic::kHeaderBytes + body + roommic::kTagBytes);
    write_be64(pkt.data(), stream_id);
    write_be32(pkt.data() + 8, seq);
    write_be64(pkt.data() + 12, uint64_t(seq) * frames + (bad_offset ? 1 : 0));

    std::vector<uint8_t> plain(body);
    for (size_t i = 0; i < frames; ++i) {
        plain[2 * i] = uint8_t(uint16_t(pcm[i]) & 0xff);
        plain[2 * i + 1] = uint8_t((uint16_t(pcm[i]) >> 8) & 0xff);
    }

    EVP_CIPHER_CTX* ctx = EVP_CIPHER_CTX_new();
    assert(ctx != nullptr);
    int out_len = 0, fin_len = 0;
    assert(EVP_EncryptInit_ex(ctx, EVP_aes_128_gcm(), nullptr, key, pkt.data()) == 1);
    assert(EVP_EncryptUpdate(ctx, nullptr, &out_len, pkt.data(), int(roommic::kHeaderBytes)) == 1);
    assert(EVP_EncryptUpdate(ctx, pkt.data() + roommic::kHeaderBytes, &out_len,
                             plain.data(), int(body)) == 1);
    assert(EVP_EncryptFinal_ex(ctx, pkt.data() + roommic::kHeaderBytes + out_len, &fin_len) == 1);
    assert(out_len + fin_len == int(body));
    assert(EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, int(roommic::kTagBytes),
                               pkt.data() + roommic::kHeaderBytes + body) == 1);
    EVP_CIPHER_CTX_free(ctx);
    return pkt;
}

int main() {
    // 1. Key parsing, short room code PBKDF2 derivation & private IP checks
    uint8_t key[16]{};
    assert(roommic::parse_hex_key("0011 2233 4455 6677 8899 aabb ccdd eeff", key));
    assert(key[0] == 0x00 && key[15] == 0xff);
    assert(!roommic::parse_hex_key("001122", key));
    assert(!roommic::parse_hex_key("zz112233445566778899aabbccddeeff", key));

    uint8_t derived[16]{}, expected_derived[16]{};
    // Cross-platform vector: PBKDF2-HMAC-SHA256("K7P4M9", "roommic-v1", 10000, 16)
    assert(roommic::parse_hex_key("80788700481293f59b30a0bdbf324491", expected_derived));
    assert(roommic::derive_room_key("k7p-4m9", derived));
    assert(std::memcmp(derived, expected_derived, 16) == 0);
    assert(roommic::derive_room_key(" K7P 4M9 ", derived));
    assert(std::memcmp(derived, expected_derived, 16) == 0);
    assert(!roommic::derive_room_key("ABC", derived)); // too short
    assert(!roommic::derive_room_key("BAD!CODE", derived)); // invalid char
    std::string gen_code;
    assert(roommic::generate_room_code(gen_code));
    assert(gen_code.size() == 7 && gen_code[3] == '-');
    assert(roommic::derive_room_key(gen_code.c_str(), derived));

    assert(roommic::is_private_ipv4(0x0a000001u)); // 10.0.0.1
    assert(roommic::is_private_ipv4(0xac100001u)); // 172.16.0.1
    assert(roommic::is_private_ipv4(0xac1ffffeu)); // 172.31.255.254
    assert(!roommic::is_private_ipv4(0xac200001u)); // 172.32.0.1
    assert(roommic::is_private_ipv4(0xc0a80105u)); // 192.168.1.5
    assert(!roommic::is_private_ipv4(0x08080808u)); // 8.8.8.8

    roommic::ReceiverCore core;
    assert(core.init(key, 10, 0.5f));
    const uint32_t phone1 = 0xc0a80114u; // 192.168.1.20
    const uint32_t phone2 = 0xc0a80115u; // 192.168.1.21
    const uint32_t pub_ip = 0x01010101u;
    std::vector<int16_t> tone1(240), tone2(240);
    for (int i = 0; i < 240; ++i) { // 1 kHz, continuous across packets
        tone1[i] = int16_t(8192 * std::sin(i * 6.2831853 / 48));
        tone2[i] = tone1[i] / 2;
    }

    // 2. Reject public IP, bad tag, bad offset
    auto p0 = make_packet(key, 0x1111ULL, 0, tone1);
    assert(!core.ingest_packet(p0.data(), p0.size(), pub_ip, 50000, 1'000'000).accepted);
    auto tampered = p0;
    tampered.back() ^= 0x01;
    assert(!core.ingest_packet(tampered.data(), tampered.size(), phone1, 50000, 2'000'000).accepted);
    auto bad_off = make_packet(key, 0x1111ULL, 0, tone1, true);
    assert(!core.ingest_packet(bad_off.data(), bad_off.size(), phone1, 50000, 3'000'000).accepted);
    assert(core.bad_packets() == 3);

    // 3. Valid packet seq=0 triggers receipt; seq=2 arrives before seq=1 (reordered!)
    auto r0 = core.ingest_packet(p0.data(), p0.size(), phone1, 50000, 10'000'000);
    assert(r0.accepted && r0.send_receipt && r0.channel == 0);
    assert(core.channel(0).queue.depth() == 240);

    auto p2 = make_packet(key, 0x1111ULL, 2, tone1);
    auto r2 = core.ingest_packet(p2.data(), p2.size(), phone1, 50000, 15'000'000);
    assert(r2.accepted && !r2.send_receipt && core.channel(0).has_held);
    assert(core.channel(0).queue.depth() == 240); // p2 held waiting for p1

    // Duplicate of held seq=2 rejected as late
    auto r2_dup = core.ingest_packet(p2.data(), p2.size(), phone1, 50000, 16'000'000);
    assert(!r2_dup.accepted && core.channel(0).late == 1);

    // Now p1 arrives -> both p1 and held p2 pushed in order!
    auto p1 = make_packet(key, 0x1111ULL, 1, tone1);
    auto r1 = core.ingest_packet(p1.data(), p1.size(), phone1, 50000, 17'000'000);
    assert(r1.accepted && !core.channel(0).has_held);
    assert(core.channel(0).queue.depth() == 720);
    assert(core.channel(0).missing == 0 && core.channel(0).expected == 3);

    // 4. Held packet timeout flush inserts 1 silence + held packet
    auto p4 = make_packet(key, 0x1111ULL, 4, tone1);
    assert(core.ingest_packet(p4.data(), p4.size(), phone1, 50000, 25'000'000).accepted);
    assert(core.channel(0).has_held);
    core.flush_timeouts(25'000'000 + 240LL * 21000LL + 1);
    assert(!core.channel(0).has_held);
    assert(core.channel(0).missing == 1 && core.channel(0).expected == 5);
    assert(core.channel(0).queue.depth() == 1200);

    // 5. Render stays silent while master muted, outputs audio once unmuted
    float stereo[256 * 2]{};
    core.render(stereo, 256);
    for (float x : stereo) assert(x == 0.0f);

    // Add second singer on slot #2 and feed enough packets to keep it playing steadily
    for (uint32_t s = 0; s < 5; ++s) {
        auto q = make_packet(key, 0x2222ULL, s, tone2);
        auto res = core.ingest_packet(q.data(), q.size(), phone2, 50001, 40'000'000 + s * 5'000'000LL);
        assert(res.accepted && res.channel == 1);
    }

    core.set_master_live(true);
    // Render while feeding packets so ramps settle and queue stays above starvation
    for (uint32_t b = 0; b < 4; ++b) {
        auto q = make_packet(key, 0x2222ULL, 5 + b, tone2);
        assert(core.ingest_packet(q.data(), q.size(), phone2, 50001, 65'000'000 + b * 5'000'000LL).accepted);
        core.render(stereo, 128);
    }
    // A 0.125 peak becomes ~0.047 at these faders before 9-12 dB of leveling.
    float loudest = 0;
    for (int i = 0; i < 128; ++i) {
        loudest = std::max(loudest, std::abs(stereo[2 * i]));
        assert(stereo[2 * i] == stereo[2 * i + 1]);
    }
    assert(loudest > 0.1f && loudest < 0.3f);

    // Mute channel 0, ensure channel 1 still audible
    core.set_channel_muted(0, true);
    assert(core.channel(0).queue.level.load() == 0.0f);

    // 6. Fill slots 2 and 3, then verify idle slot replacement + retired stream rejection
    auto s3 = make_packet(key, 0x3333ULL, 0, tone1);
    auto s4 = make_packet(key, 0x4444ULL, 0, tone1);
    assert(core.ingest_packet(s3.data(), s3.size(), phone1, 50002, 90'000'000).channel == 2);
    assert(core.ingest_packet(s4.data(), s4.size(), phone2, 50003, 90'000'000).channel == 3);

    // 5th stream while all 4 active -> rejected
    auto s5 = make_packet(key, 0x5555ULL, 0, tone1);
    assert(!core.ingest_packet(s5.data(), s5.size(), phone1, 50004, 100'000'000).accepted);

    // After >3s idle, oldest slot (channel 0, last_ns=25ms) is replaced and 0x1111 retired
    const int64_t later = 90'000'000 + roommic::kIdleReplaceNs + 1'000'000;
    auto r5 = core.ingest_packet(s5.data(), s5.size(), phone1, 50004, later);
    assert(r5.accepted && r5.channel == 0 && core.channel(0).stream_id == 0x5555ULL);

    // Retired stream 0x1111 can no longer be accepted
    auto old_pkt = make_packet(key, 0x1111ULL, 5, tone1);
    assert(!core.ingest_packet(old_pkt.data(), old_pkt.size(), phone1, 50000, later + 1'000'000).accepted);

    // 7. A returning phone keeps its number, even when other numbers are free
    roommic::ReceiverCore room;
    assert(room.init(key, 10));
    const auto join = [&](uint64_t id, uint32_t ip, uint16_t port, int64_t ms) {
        auto packet = make_packet(key, id, 0, tone1);
        return room.ingest_packet(packet.data(), packet.size(), ip, port, ms * 1'000'000).channel;
    };
    assert(join(1, phone1, 50000, 1000) == 0);
    assert(join(2, phone2, 50000, 1000) == 1);
    assert(join(3, phone2, 50001, 5000) == 1);
    // Two live senders at one address do not replace each other
    assert(join(4, phone2, 50002, 5100) == 2);
    // Browser phones share the bridge's address and are told apart by port
    const uint32_t bridge = 0xc0a80101u, tablet = 0xc0a80130u;
    room.set_phone(bridge, 40000, tablet);
    assert(join(5, bridge, 40000, 5200) == 3);
    assert(room.channel(3).phone_ip == tablet);
    room.set_phone(bridge, 40001, phone1);
    assert(join(6, bridge, 40001, 9000) == 0);
    room.set_phone(bridge, 40002, tablet);
    assert(join(7, bridge, 40002, 9000) == 3);
    // Only the bridge's own address uses the mapping
    assert(join(8, phone2, 40001, 9100) == 1);

    puts("linux core tests passed");
    return 0;
}
