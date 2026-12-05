#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
mkdir -p data/wifi
cd data/wifi
if [[ ! -s pairing-code.txt ]]; then
  openssl rand -hex 6 > pairing-code.tmp
  mv pairing-code.tmp pairing-code.txt
fi
if [[ ! -s ca.key ]]; then
  openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out ca.key
fi
if [[ ! -s Coco-WiFi-CA.crt ]]; then
  openssl req -x509 -new -key ca.key -sha256 -days 3650 -subj '/CN=Coco Wi-Fi CA' \
    -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -addext 'nameConstraints=critical,permitted;DNS:coco.local,permitted;IP:10.0.0.0/255.0.0.0,permitted;IP:172.16.0.0/255.240.0.0,permitted;IP:192.168.0.0/255.255.0.0' \
    -out ca.tmp && mv ca.tmp Coco-WiFi-CA.crt
fi
addr=$(ip -4 -o addr show wlan0 scope global | awk 'NR==1 {split($4,a,"/"); print a[1]}')
names="DNS:coco.local"
if [[ -n "$addr" ]]; then names+=",IP:$addr"; fi
if [[ -s server.crt && -s server.key ]] && openssl x509 -in server.crt -checkend 2592000 -noout >/dev/null; then
  if [[ -z "$addr" ]] || openssl x509 -in server.crt -checkip "$addr" -noout | grep -q 'does match'; then
    exit 0
  fi
fi
if [[ ! -s server.key ]]; then
  openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out server.key
fi
openssl req -new -key server.key -subj '/CN=coco.local' -out server.csr
openssl x509 -req -in server.csr -CA Coco-WiFi-CA.crt -CAkey ca.key -CAcreateserial \
  -sha256 -days 180 -out server.tmp -extfile <(printf '%s\n' \
  'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature' \
  'extendedKeyUsage=serverAuth' "subjectAltName=$names")
mv server.tmp server.crt
if [[ ${1:-} == --renew ]]; then
  systemctl --user try-restart coco.service
fi
