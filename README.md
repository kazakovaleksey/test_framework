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
| `config/test_settings.yaml` | AKIP power-cycle settings and reusable test cases |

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

## Running Tests

Run all tests with Allure results:

```bash
pytest   --device-id=cbu1.1_19 --alluredir=allure-results
```

For a clean current run, clear previous result files before pytest:

```powershell
Remove-Item -Recurse -Force allure-results, allure-report -ErrorAction SilentlyContinue
pytest --device-id=cbu1.1_19 --alluredir=allure-results
allure generate allure-results --clean -o allure-report
```

To keep Allure history while showing only the latest run on the main page:

```powershell
if (Test-Path allure-report\history) {
    New-Item -ItemType Directory -Force allure-results | Out-Null
    Copy-Item -Recurse -Force allure-report\history allure-results\history
}
allure generate allure-results --clean -o allure-report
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
