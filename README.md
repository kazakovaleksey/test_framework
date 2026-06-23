# CBU HW BSW Test Tool

Pytest-based hardware autotests for CBU targets behind a jump host.

The suite checks target availability, network interfaces, LTE modems, CPU/RAM,
iperf3 throughput, NVMe write speed, firmware update flows, test-layer
installation, and AKIP-controlled power reboot.

## Requirements

- Python 3.10+
- SSH access to the jump host
- Allure command line if HTML reports are needed

Install Python dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuration

Main configs live in `config/`.

| File | Purpose |
| --- | --- |
| `config/host.yaml` | Active CBU selection, jump host, target hosts |
| `config/firmware.yaml` | Firmware profiles selected by `active_cbu` |
| `config/interfaces.yaml` | Interface profiles selected by `active_profile` |
| `config/usb_serial.yaml` | USB serial aliases resolved through `udevadm` |
| `config/power_reboot.yaml` | AKIP power-cycle settings |

### Select CBU

Choose the active hardware profile in `config/host.yaml`:

```yaml
active_cbu: cbu1_1
```

or:

```yaml
active_cbu: cbu2_0
```

Target-specific connectivity expectations are configured under each host:

```yaml
lte1:
  host: 192.168.1.1
  checks:
    lte:
      modems: 4

wifi1:
  host: 192.168.1.20
  checks:
    wifi:
      adapters: 2
      txpower_dbm:
        wlan0: 27.0
        wlan1: 23.0
```

## Running Tests

Run all tests with Allure results:

```bash
pytest   --device-id=cbu1.1_19 --alluredir=allure-results
```

Useful subsets:

```bash
pytest tests/connectivity
pytest tests/throughput/test_iperf_jump.py
pytest tests/throughput/test_iperf_target.py
pytest tests/throughput/test_nvme.py
pytest tests/update
pytest tests/power
```

Run only selected target host(s):

```bash
pytest tests/update/test_firmware_update_USB.py --device-id=cbu1.1_19 --target lte1 --alluredir=allure-results
pytest tests/connectivity --target lte1,nvme1
pytest tests/connectivity --target lte1 --target nvme1
```

`--target` filters parametrized target tests during collection. For target-to-target
iperf tests both sides must be selected, so use at least two targets.

Markers:

```bash
pytest -m smoke
pytest -m throughput
pytest -m firmware
pytest -m power
```

## Output

- Console log: pytest live log
- File log: `logs/test.log`
- Allure artifacts: `allure-results/`
- Generated summaries: `report/`
  - `iperf_summary_<device_id>.html`
  - `nvme_summary_<device_id>.html`
  - `test_layer_uuids.json`

`--device-id` can be used to label generated summaries:

```bash
pytest --device-id lab-1
```

## Notes
