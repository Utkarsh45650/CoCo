@echo off
setlocal
echo Connecting to Coco. Keep this window open while using the app.
echo Open http://localhost:8081 in your browser once connected.
ssh -T -N -i "%USERPROFILE%\.ssh\id_ed25519_coco_pi" -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:8081:127.0.0.1:8080 coco@coco.local
if errorlevel 1 pause
