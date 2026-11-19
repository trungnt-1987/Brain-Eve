# Security checks on a live deployment

| Script | Purpose | Task |
|---|---|---|
| `eve062-vm-check.sh` | Re-runs the M1 attack tests (Host, Origin, CORS, headers, `X-Real-IP` spoofing, file permissions, published ports, real login, cookie flags, SHA-256 session storage, logout) against the Docker Compose stack on the VM. `--rotate` also tests master key rotation while the server runs (F4). | EVE-062 |

Run on the VM after each update (regression test, ISO/IEC 27001:2022 A.8.29):

```bash
bash /opt/brain-eve/tests/security/eve062-vm-check.sh            # read-mostly checks
bash /opt/brain-eve/tests/security/eve062-vm-check.sh --rotate   # plus F4 (back up the new key after!)
```

The script restarts `eve-server` once (clears in-memory IP lockouts), makes one failed login
with a non-existent user, signs the owner in and out once, and needs `sudo` to read file
permissions under `deploy/volumes`. Password and TOTP are read from the terminal and never
printed or stored. The report is written to `~/eve062-<timestamp>.log` (mode 600).
