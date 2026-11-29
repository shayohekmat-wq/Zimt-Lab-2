"""Prepare an offline handoff from a verified CI candidate, without signing inputs."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zipfile import BadZipFile, ZIP_STORED, ZipFile, ZipInfo

import eimer_signer as signer


REPO = "https://github.com/shayohekmat-wq/Zimt-Lab-2"
# Update this pair only after reviewing and testing a new private signer.
SIGNER_COMMIT = "15f5dedaf0afca63160f935bdb7d07db89d4a13b"
SIGNER_SHA256 = "8826080982160308330a7b2c6a303bceee39cd58e98e121e37472832130e1d12"


def instructions(version, commit, run_id, apk_hash):
    return f"""Eimer-Liste • Privates Signierpaket • Build {version}

CI-Lauf: {REPO}/actions/runs/{run_id}
Quell-Commit: {commit}
Paket: {signer.PACKAGE}
versionCode: {version}
SHA-256 von kandidat.bin: {apk_hash}
SHA-256 des Originalzertifikats: {signer.CERT_SHA256}

Auf dem privaten Release-Arbeitsplatz

1. Vor dem Entpacken den SHA-256 der ZIP-Datei mit der Übergabe oder der
   Zusammenfassung des erfolgreich abgeschlossenen CI-Laufs vergleichen.
   In ein eigenes leeres Verzeichnis entpacken. Voraussetzung sind Linux,
   macOS oder WSL, Python ab 3.11, JDK mit keytool und die Android SDK Build
   Tools mit aapt und apksigner im PATH. Der Ablauf funktioniert offline.

2. Den SHA-256 von eimer_signer.py vor dem Ausführen mit dem separat
   geprüften Signierer abgleichen. Alternativ dessen vertraute lokale Kopie
   für die Befehle verwenden.
   SHA-256: {SIGNER_SHA256}
   Quelle: {REPO}/blob/{SIGNER_COMMIT}/tools/eimer_signer.py

3. Auf einem eingerichteten Arbeitsplatz genügt der vorhandene private Mount
   oder die Registrierung. Bei der ersten Verwendung EIMER_LIBRARY_DIR auf
   den absoluten, geschützten Ordner mit den zwei Originaldateien setzen.
   Die Dateien dort belassen. Im entpackten Verzeichnis den Zugang prüfen:

     python3 -I -B eimer_signer.py status

4. LETZTER_VERSIONSCODE in der lokalen Shell auf die höchste bereits
   ausgegebene Versionsnummer laut Release-Historie setzen. Dann ausführen:

     python3 -I -B eimer_signer.py sign kandidat.bin Eimer-Liste-{version}-UPDATE.apk --sha256 {apk_hash} --previous-version-code "$LETZTER_VERSIONSCODE"

   Die fertige APK erscheint nach Prüfung von Paket, Versionsfolge,
   Originalzertifikat und den APK-Signaturen v2 und v3. Ihren ausgegebenen
   SHA-256 im Release-Protokoll festhalten und das Update über einer
   Testinstallation mit Bestandsdaten prüfen.
"""


def pack(apk, output, commit, run_id, apk_hash):
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or run_id < 1:
        raise ValueError("Der vollständige Git-Commit und eine positive CI-Laufnummer sind erforderlich.")
    source = Path(signer.__file__).read_bytes()
    if hashlib.sha256(source).hexdigest() != SIGNER_SHA256:
        raise ValueError("Der private Signierer weicht von der geprüften Fassung ab.")

    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        snapshot = Path(temp) / "kandidat.bin"
        shutil.copyfile(apk, snapshot)
        if signer.fingerprint(snapshot) != apk_hash:
            raise ValueError("Der APK-Hash weicht vom CI-Nachweis ab.")
        with ZipFile(snapshot) as candidate:
            revision_file = "META-INF/version-control-info.textproto"
            if candidate.namelist().count(revision_file) != 1:
                raise ValueError("Der eingebettete Git-Nachweis fehlt oder ist mehrdeutig.")
            revisions = re.findall(rb'^\s*revision:\s*"([0-9a-f]{40})"\s*$', candidate.read(revision_file), re.M)
            if revisions != [commit.encode()]:
                raise ValueError("Der eingebettete Git-Commit weicht vom CI-Lauf ab.")
        badging = signer.run("aapt", "dump", "badging", snapshot).decode()
        package = re.search(r"^package: name='([^']+)' versionCode='([0-9]+)'", badging, re.M)
        if not package or package[1] != signer.PACKAGE or int(package[2]) < 1:
            raise ValueError("Das Manifest enthält keine gültige Eimer-Liste-Version.")

        bundle = Path(temp) / "handoff.zip"
        with ZipFile(bundle, "w", compression=ZIP_STORED) as archive:
            # Fixed names and ZIP timestamps keep the handoff reproducible and exclude private files.
            with snapshot.open("rb") as inp, archive.open(ZipInfo("kandidat.bin"), "w") as out:
                shutil.copyfileobj(inp, out)
            archive.writestr(ZipInfo("eimer_signer.py"), source)
            guide = instructions(package[2], commit, run_id, apk_hash)
            archive.writestr(ZipInfo("SIGNIEREN.txt"), guide.encode("utf-8"))
        digest = signer.fingerprint(bundle)
        os.link(bundle, output)
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--ci-run", required=True, type=int)
    parser.add_argument("--sha256", required=True, help="SHA-256 of the unsigned APK from the verified CI run")
    args = parser.parse_args()
    os.umask(0o077)
    digest = pack(args.apk, args.output, args.commit, args.ci_run, args.sha256)
    print(f"{digest}  {args.output.name}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, BadZipFile) as error:
        sys.exit(str(error))
