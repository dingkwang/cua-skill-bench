#!/usr/bin/env bash
# Download the OS-Omni Linux v3 image, boot it under QEMU/KVM, start the guest
# runtime on guest port 5001 (host 127.0.0.1:15001), and save snapshot "baseline".
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VM="${VM_DIR:-/mnt/vm}"
OS_OMNI="${OS_OMNI:?set OS_OMNI to the OS-Omni checkout}"
PY="${BENCH_PYTHON:-python3}"
DIAG="${DIAG_DIR:-$VM/diag}"
QMP="$VM/qmp.sock"
URL="https://huggingface.co/datasets/Cloudriver/OS-Omni-VM/resolve/main/linux/v3/os-omni-linux-ubuntu-x86-vm-20260831-v3.tar.zst"
TOKEN=linuxbench-runtime-token
mkdir -p "$VM" "$DIAG"
log() { echo "[vm_up $(date +%H:%M:%S)] $*"; }
shot() { "$PY" "$HERE/qmp.py" "$QMP" shot "$DIAG/$1.png" >/dev/null 2>&1 || true; }

if [ ! -f "$VM/Ubuntu-x86/Ubuntu.vmx" ]; then
  log "downloading + extracting image (13 GB compressed)"
  auth=(); [ -n "${HF_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $HF_TOKEN")
  curl -fsSL --retry 5 "${auth[@]}" "$URL" | zstd -d -T0 | tar -x -C "$VM"
fi
VMX="$VM/Ubuntu-x86/Ubuntu.vmx"
grep -iE 'memsize|numvcpus|virtualDev|\.present|fileName|firmware|guestOS' "$VMX" > "$DIAG/vmx.txt" || true
cat "$DIAG/vmx.txt"

DISK="$VM/Ubuntu-x86/Ubuntu-cl3-compact-000001.vmdk"
OVL="$VM/overlay.qcow2"
[ -f "$OVL" ] || qemu-img create -q -f qcow2 -b "$DISK" -F vmdk "$OVL"

# Disk controller: mirror the VMware config so the guest kernel finds its root disk.
if grep -qi '^nvme0.present *= *"TRUE"' "$VMX"; then
  DISKDEV=(-device nvme,drive=d0,serial=osomni)
elif grep -qi '^sata0.present *= *"TRUE"' "$VMX"; then
  DISKDEV=(-device ahci,id=ahci -device ide-hd,drive=d0,bus=ahci.0)
elif grep -qi 'scsi0.virtualDev *= *"pvscsi"' "$VMX"; then
  DISKDEV=(-device pvscsi,id=scsi -device scsi-hd,drive=d0,bus=scsi.0)
else
  DISKDEV=(-device lsi53c895a,id=scsi -device scsi-hd,drive=d0,bus=scsi.0)
fi
FW=()
if grep -qi '^firmware *= *"efi"' "$VMX"; then
  cp /usr/share/OVMF/OVMF_VARS_4M.fd "$VM/vars.fd" 2>/dev/null || cp /usr/share/OVMF/OVMF_VARS.fd "$VM/vars.fd"
  CODE=$(ls /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd 2>/dev/null | head -1)
  FW=(-drive if=pflash,format=raw,readonly=on,file="$CODE" -drive if=pflash,format=raw,file="$VM/vars.fd")
fi
MEM="${VM_MEM:-4096}"
CPUS="${VM_CPUS:-$(nproc)}"

log "booting (mem=${MEM}M cpus=$CPUS disk=${DISKDEV[*]} fw=${FW:+efi})"
qemu-system-x86_64 -enable-kvm -cpu host -machine q35 -m "$MEM" -smp "$CPUS" "${FW[@]}" \
  -drive file="$OVL",if=none,id=d0,format=qcow2 "${DISKDEV[@]}" \
  -netdev user,id=n0,hostfwd=tcp:127.0.0.1:15000-:5000,hostfwd=tcp:127.0.0.1:15001-:5001,hostfwd=tcp:127.0.0.1:2222-:22 \
  -device e1000,netdev=n0 -vga std -display none -usb -device usb-tablet \
  -qmp unix:"$QMP",server=on,wait=off -serial file:"$DIAG/serial.log" \
  -pidfile "$VM/qemu.pid" -daemonize

health() { curl -s -m 5 "http://127.0.0.1:$1/health" >/dev/null 2>&1; }
log "waiting for a guest runtime on guest :5000 or :5001"
for i in $(seq 1 90); do
  if health 15001 || health 15000; then break; fi
  [ $((i % 6)) -eq 0 ] && shot "boot_$i"
  sleep 10
done
shot boot_ready
health 15001 || health 15000 || { log "no guest runtime after 15 min"; exit 1; }

# guest_exec PORT SCRIPT: run bash in the guest through whichever runtime answers.
guest_exec() {
  "$PY" - "$1" "$2" <<'PY'
import base64, json, sys, urllib.request
port, script = sys.argv[1], sys.argv[2]
b = base64.b64encode(script.encode()).decode()
cmd = f"echo {b} | base64 -d | bash"
H = {"Content-Type": "application/json", "Authorization": "Bearer linuxbench-runtime-token"}
def post(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(), H)
    return json.load(urllib.request.urlopen(req, timeout=300))
errs = []
for path, body in (("/action", {"action": {"type": "run_bash", "script": cmd, "timeout_ms": 240000}}),
                   ("/execute", {"command": ["bash", "-lc", cmd]})):
    try:
        r = post(path, body)
        print(r.get("message") or r.get("output") or "", r.get("error") or "", sep="")
        sys.exit(0)
    except Exception as e:  # noqa: BLE001
        errs.append(f"{path}: {e}")
print("\n".join(errs), file=sys.stderr); sys.exit(1)
PY
}

if ! health 15001; then
  log "starting repo runtime_server.py on guest :5001 via guest :5000"
  RS_B64=$(base64 -w0 "$OS_OMNI/platforms/linux/guest/runtime_server.py")
  guest_exec 15000 "echo $RS_B64 | base64 -d > /tmp/runtime_server.py
export DISPLAY=:0 XAUTHORITY=\${XAUTHORITY:-\$HOME/.Xauthority}
for v in \$(env | grep -o '^WERKZEUG_[A-Z_]*'); do unset \$v; done
setsid -f python3 /tmp/runtime_server.py --host 0.0.0.0 --port 5001 --token $TOKEN >/tmp/rs5001.log 2>&1
sleep 4; tail -5 /tmp/rs5001.log" || true
  for i in $(seq 1 12); do health 15001 && break; sleep 5; done
fi
if ! health 15001; then
  log "repo runtime did not come up; reusing guest :5000 runtime on host :15001"
  "$PY" "$HERE/qmp.py" "$QMP" hmp "hostfwd_remove tcp:127.0.0.1:15001" || true
  "$PY" "$HERE/qmp.py" "$QMP" hmp "hostfwd_add tcp:127.0.0.1:15001-:5000"
  sleep 2; health 15001 || { log "runtime unreachable"; exit 1; }
fi

log "display 1920x1080, disable lock"
guest_exec 15001 'export DISPLAY=:0
out=$(xrandr | awk "/ connected/{print \$1; exit}")
xrandr --output "$out" --mode 1920x1080 2>/dev/null || xrandr -s 1920x1080 || true
gsettings set org.gnome.desktop.screensaver lock-enabled false 2>/dev/null || true
gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null || true
xset s off -dpms 2>/dev/null || true
xrandr | head -3' || true
curl -s -m 30 -H "Authorization: Bearer $TOKEN" http://127.0.0.1:15001/observe \
  | "$PY" -c 'import json,sys;d=json.load(sys.stdin);print("observe:",d.get("width"),"x",d.get("height"),d.get("foreground_app"))' || true
shot baseline

log "savevm baseline"
"$PY" "$HERE/qmp.py" "$QMP" hmp "savevm baseline"
"$PY" "$HERE/qmp.py" "$QMP" hmp "info snapshots"
log "ready"
