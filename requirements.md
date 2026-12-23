# Requirements

1. It should have dry-run (idealy) checks what's already present etc.
2. It should be fully rerunnable (idempotent)
3. It should be modular (if additional configuration needed for some add, we can have module for that)
4. Implemented in python
5. Uses yaml for packages listings and other config
6. If has dynamic config to global yaml mapping. If there is no such package - don't run config. to keep it expandable or just have like "config preset" that I can point to some py file with standartized interface
7. It sould provide detailed logs
8. It should have config for hotkeys and terminal aliases
9. It should have support for automatically seeding scrips for the terminal
   - for example I fill need a custom script that I can hide with alias, i put it in ./scripts and when I run the command it will put the script in the correct place and will add an alias for it
10. main script should be setup.sh that installs python and runs the main.py
11. ./main.py is an orcestration script all the infrastructure is in the utils.py and every package/stage/module specific stuff in a separate named `./modules/<module>/<module/stage/package>.py files.` each `./modules/<module>` may have additional dirs for config files if needed (like for nvim setup or rofi)
12. ./README.md should have documentation for how to maintain and extend this script
13. it should update system by default (update versions for installed packages)
14. it should clean up unused packages.
