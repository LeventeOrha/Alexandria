from ui.cmd import CMD
from ui.gui import main
import sys
import alexandria.utils as u

params = u.readSettings()
if (params["GUI_useage"]) and ("-d" not in sys.argv):
    main(params)
elif "-d" in sys.argv: # Debugging "mode"
    main(params, True)
else:
    cmd = CMD(params)
    cmd.main()