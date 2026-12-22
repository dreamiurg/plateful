# Plateful Quick

Plateful Quick rearranges parts in a Bambu Studio 3MF project to fit them on fewer build plates.
It works locally and uses each part’s actual outline, so two L-shaped parts can interlock or
a small part can fit inside a ring.

[Plateful website](https://dreamiurg.net/plateful/) · [Source code](https://github.com/dreamiurg/plateful)

## Install

Use Python 3.11–3.14 in a virtual environment. Install this checkout with `python -m pip install .`
or install directly from GitHub.

```sh
python -m pip install git+https://github.com/dreamiurg/plateful.git
```

## Pack a project

Save a project in Bambu Studio, then run Quick from the folder containing the file.

```sh
plateful project.3mf
```

Open `project.packed.3mf` in Bambu Studio and check the sliced preview before printing.
The original file stays unchanged. Quick keeps the project’s printer, groups parts by filament,
and leaves locked plates and plates with supports in place. The plate count can stay the same.

Quick tries rotations in 15° steps and leaves 2 mm between parts and 1 mm along the plate edge.
For a wider gap and quarter turns, run the following command.

```sh
plateful project.3mf --clearance 3 --rotation-step 90 -o arranged.3mf
```

Quick packs for by-layer printing. Use `--by-layer` to switch the packed copy to that sequence.
Use `--verify` to slice the result with a local installation of Bambu Studio. Set `BAMBU_STUDIO`
to its executable if Plateful cannot find it. Run `plateful --help` for nozzle and plate settings.

## License

Plateful is licensed under the [PolyForm Noncommercial License 1.0.0](https://github.com/dreamiurg/plateful/blob/main/LICENSE).
