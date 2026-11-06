# Dispatched seats

Read this before you launch, observe or recover a seat that runs through `dispatch`.

Select one of dispatch's completion routes for each launch. Arc delivers no callback. Launch `dispatch.py` in the foreground with `--arc-dispatch --log PATH` and the requested launch flags. Save its launch ID and any printed log or result paths. Run its printed observation command for your shell with `--wait-launch LAUNCH_ID` as a separate background command. Carry `--read-only` for reviewers. The host must notify the coordinator when observation exits. Keep the same launch when native identity remains pending or observation reaches a deadline. At `outcome: deadline`, run the printed observation command again as the next background command. If `dispatch.py` fails before it reaches Arc, retry once with `dispatch.sh` and the same flags. Native `wait_agent` cannot observe a detached CLI job. Read a detached launch's log once for immediate failure.
