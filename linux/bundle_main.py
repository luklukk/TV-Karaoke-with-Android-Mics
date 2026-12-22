"""Entry point for the Python resources embedded directly in the Linux ELF."""

import sys

mode = sys.argv.pop(1)
if mode == "service":
    import manage

    try:
        manage.main()
    except (OSError, ValueError, manage.subprocess.SubprocessError) as error:
        sys.exit(f"RoomMic service: {error}")
elif mode in ("lan", "cli"):
    import lan

    lan.main()
elif mode == "newest":
    import json
    import manage

    try:
        newest = manage.newest()
        newer = bool(newest) and manage.number(newest) > manage.number(manage.version(manage.BASE))
        print(json.dumps({"latest": newest, "available": newer}))
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"Update check failed: {error}")
elif mode == "outputs":
    import routes

    routes.main()
else:
    sys.exit("Use roommic --help")
