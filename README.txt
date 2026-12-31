SIMBA 1.3

Start:    double-click Start-Simba.bat (it needs Python and, the first time, the internet)
Help:     say or type "help"
Settings: right-click Simba, or the lion beside the clock

Folders
  simba/      the program: ui (windows), voice (ears and mouth), core (understanding), features, tools, windows
  config/     your routines and your own commands (open them from Settings, Routines)
  assets/     the animation          models/  wake word and speech detection
  voices/     downloaded voices      tests/   automatic checks (py -m pytest)

To add a voice service, copy simba/voice/engines/elevenlabs.py, change it, and restart. It appears in Settings, Voice.
To add a tool, put a .py file in simba/tools with a TOOLS list. Copy daily.py as an example.

Your settings, reminders and voice training are kept in your Windows user folder, in files that start with .simba
The noise recordings used to train the wake word are for non-commercial use only.
