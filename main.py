"""Entry point for the Game Detector & Timed Launcher desktop app."""

from app import GameLauncherApp


def main() -> None:
    app = GameLauncherApp()
    app.mainloop()


if __name__ == "__main__":
    main()
