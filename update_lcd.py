"""One-time HomeGPT Uno update. Close HomeGPT and Serial Monitor first."""
import os
import subprocess
import time
from pathlib import Path
from serial.tools import list_ports


def main():
    ports = [p.device for p in list_ports.comports()
             if p.vid in (0x2341, 0x2A03) and p.pid in (0x0043, 0x0001)]
    if len(ports) != 1:
        raise SystemExit("Connect exactly one HomeGPT Arduino Uno.")
    local = Path(os.environ["LOCALAPPDATA"])
    avr = local / "Arduino15/packages/arduino/tools/avrdude/8.0.0-arduino1"
    tool = [avr / "bin/avrdude.exe", "-C", avr / "etc/avrdude.conf",
            "-p", "atmega328p", "-c", "arduino", "-P", ports[0], "-b", "115200", "-D", "-U"]
    backup = Path("uno-before-listening.hex")
    if backup.exists():
        backup = Path(f"uno-before-update-{time.time_ns()}.hex")
    cli = local / "Programs/Arduino IDE/resources/app/lib/backend/resources/arduino-cli.exe"
    subprocess.run([cli, "compile", "--fqbn", "arduino:avr:uno", "--build-path",
                    Path.cwd() / "uno-build", "HomeGPT_Arduino"], check=True)
    print("Backing up Uno on", ports[0], flush=True)
    subprocess.run(tool + [f"flash:r:{backup}:i"], check=True)
    if not backup.is_file() or backup.stat().st_size < 100:
        raise SystemExit("Incomplete backup. Upload cancelled.")
    subprocess.run(tool + ["flash:w:uno-build/HomeGPT_Arduino.ino.hex:i"], check=True)
    print("Uno updated and verified. Run START_HOMEGPT.cmd.")


if __name__ == "__main__":
    main()
