"""Send generated PCM from the Android test APK to a muted Mac receiver."""
import os
import re
import subprocess
import sys

address, serial, target = sys.argv[1:]
with subprocess.Popen(['.tools/roommic-mac', address, target, '23'],
                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                      env=dict(os.environ, ROOMMIC_PIPE_KEY='1'), text=True) as rx:
    print(rx.stdout.readline().strip())
    key = rx.stdout.readline().strip()
    assert re.fullmatch('[a-f0-9]{32}', key)
    tx = subprocess.Popen(['adb','-s',serial,'shell','am','instrument','-w',
                           '-e','class','dev.roommic.WirelessBench',
                           '-e','wireless','synthetic','-e','host',address,
                           '-e','room',key,'-e','frames','240','-e','seconds','18',
                           'dev.roommic.test/androidx.test.runner.AndroidJUnitRunner'],
                          stdout=subprocess.PIPE, text=True)
    lines = list(rx.stdout)
    status = tx.communicate(timeout=10)[0]
    for line in lines:
        print(line.strip())
    assert 'OK (1 test)' in status and rx.wait()==0
    assert any('peak=512' in row for row in lines)
