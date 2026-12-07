-- Entry point. Load order matters: options set <leader> before plugins map keys.
require("core.options")
require("core.keymaps")
require("core.autocmds")
require("core.lazy")
