"""Build and verify the Pi-specific Android app with a JDK and Android SDK tools."""
import argparse
import ipaddress
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import zipfile

source = Path(__file__).resolve().parent
root = source.parent
parser = argparse.ArgumentParser()
parser.add_argument("--tools", type=Path, required=True, help="SDK build-tools directory")
parser.add_argument("--jar", type=Path, required=True, help="Android platform android.jar")
parser.add_argument("--jdk", type=Path, required=True, help="JDK installation directory")
parser.add_argument("--hotspot-ip", type=ipaddress.IPv4Address, help="Pi's fallback address on the phone hotspot")
args = parser.parse_args()
lib = args.jar.resolve()
tools = args.tools.resolve()
jdk = args.jdk.resolve() / "bin"
output = root / "data/android"
output.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()

def run(*command):
    subprocess.run([str(arg) for arg in command], check=True, env=env)

with tempfile.TemporaryDirectory() as temp:
    work = Path(temp)
    classes = work / "classes"
    classes.mkdir()
    res = work / "res"
    shutil.copytree(source / "res", res)
    (res / "values").mkdir(exist_ok=True)
    (res / "values/hotspot.xml").write_text(
        f'<resources><string name="hotspot_address">{args.hotspot_ip or ""}</string></resources>',
        encoding="utf-8")
    (res / "raw").mkdir()
    shutil.copyfile(root / "data/phone/Coco-WiFi-CA.crt", res / "raw/coco_ca.crt")
    resources = work / "resources.zip"
    unsigned = work / "unsigned.apk"
    run(tools / "aapt2", "compile", "--dir", res, "-o", resources)
    run(tools / "aapt2", "link", "-o", unsigned, "-I", lib, "--java", work / "generated",
        "--manifest", source / "AndroidManifest.xml", resources)
    run(jdk / "javac", "--release", "8", "-encoding", "UTF-8", "-classpath", lib, "-d", classes,
        *source.glob("src/**/*.java"), *(work / "generated").rglob("*.java"))
    dex = work / "dex"
    dex.mkdir()
    run(jdk / "java", "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8",
        "--min-api", "26", "--lib", lib, "--output", dex, *classes.rglob("*.class"))
    with zipfile.ZipFile(unsigned, "a") as apk:
        apk.write(dex / "classes.dex", "classes.dex", compress_type=zipfile.ZIP_DEFLATED)
    aligned = work / "aligned.apk"
    run(tools / "zipalign", "-f", "4", unsigned, aligned)

    # Retain the local signing identity so updates can replace this installation.
    key = output / "coco-signing.p12"
    password = output / "signing-password.txt"
    if not password.exists():
        with password.open("x") as f:
            f.write(secrets.token_urlsafe(32))
    env["COCO_SIGN_PASS"] = password.read_text().strip()
    if not key.exists():
        run(jdk / "keytool", "-genkeypair", "-keystore", key, "-storetype", "PKCS12",
            "-storepass:env", "COCO_SIGN_PASS", "-alias", "coco", "-keyalg", "RSA", "-keysize", "3072",
            "-validity", "10000", "-dname", "CN=Coco Android")
    signer = tools / "lib/apksigner.jar"
    result = work / "Coco.apk"
    run(jdk / "java", "-jar", signer, "sign", "--ks", key, "--ks-pass", "env:COCO_SIGN_PASS",
        "--out", result, aligned)
    run(jdk / "java", "-jar", signer, "verify", "--verbose", result)
    shutil.copyfile(result, output / "Coco.apk")
    print(output / "Coco.apk")
