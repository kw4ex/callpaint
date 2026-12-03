# CallPaint (experimental)

Type a short message, such as your callsign, and make a sound file that paints it on another station's waterfall (spectrum painting), with an optional CW ID in the same file. The program then helps you put the file into a Thetis Voice Record/Play slot or the WaveList Player, and lets you see and manage the stored files (yours and the ones in Thetis) from a menu. Nothing is ever deleted from Thetis: removed files are moved to a backup folder and can be restored.

**It cannot transmit.** It only makes and copies sound files. Playing a file in Thetis can key the transmitter, so read the Safety part of the guide first.

- Windows: download `Install_CallPaint.bat` from Releases, double-click it. It installs into `C:\RadioScripts\CallPaint`.
- Mac (fewest keystrokes): open Terminal, paste this one line and press Return. It downloads the installer and runs it, with no permission or Apple security questions:

  `cd ~/Downloads && curl -fsSLO https://github.com/kw4ex/callpaint/releases/latest/download/Install_CallPaint_Mac.command && bash Install_CallPaint_Mac.command`

  Or download `Install_CallPaint_Mac.zip` from Releases, double-click it to unpack, then double-click the installer inside (first time: right-click, Open). It installs into `~/RadioScripts/CallPaint`. Thetis itself is Windows software, so on a Mac you make the files here and copy them into Windows (for example in Parallels).
- Needs Python 3.8 or newer (the installer can offer to install it). No other packages.
- Guides: `docs/guides/CallPaint_Guide.pdf` (Windows), `docs/guides/CallPaint_Mac_Guide.pdf` (Mac)
- Tests: `Run_Selftest.bat` (temporary folders only, no radio needed)

This is an experimental version. It works on its own and may later also be built into [KPA Bridge](https://github.com/kw4ex/kpa-bridge).

A painted callsign does not replace station identification. A CW ID at no more than 20 wpm is an accepted way to identify.

Design and on-air testing by KW4EX. No warranty, use at your own risk.
Not made, approved or supported by Thetis, NereusSDR, FlexRadio or Elecraft.

MIT licence, see `LICENSE`.
