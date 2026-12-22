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
elif mode == "outputs":
    import routes

    routes.main()
else:
    sys.exit("Use roommic --help")
