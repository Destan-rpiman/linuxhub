"""PyInstaller entry point (keeps package-relative imports working)."""

from linuxhub.app import main

if __name__ == "__main__":
    raise SystemExit(main())
