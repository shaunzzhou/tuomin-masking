# Developer Debug Scripts

These scripts are ad-hoc utilities used for reproducing masking scenarios and testing preprocessors manually. They are not part of the automated pytest suite.

## Usage

Activate the project environment and run a script directly:

```bash
uv run python dev_scripts/test_complete_image_masking.py
```

Each script may expect sample files from the `data/` folder or other assets referenced in the code. Update the scripts or paths as needed for your local experiments.

## Contributing

If a script graduates into a repeatable regression test, move it under `tests/` and convert it to pytest. Keep only exploratory tooling in this directory.

## Sample Assets

PDFs and images used by these scripts live under `data/samples/`. Update script paths accordingly, e.g. `DEV_SAMPLES = Path(__file__).parents[1] / "data" / "samples"`.

## Outputs

Scripts write intermediate artifacts to `data/dev_outputs/` and diagnostic files to `data/debug/`. You can wipe these folders between experiments.
