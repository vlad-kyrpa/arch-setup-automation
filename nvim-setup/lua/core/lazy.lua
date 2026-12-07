-- Package manager: lazy.nvim. Clones itself on first start, then loads every
-- spec file in lua/plugins/. Manage plugins with :Lazy; exact versions are
-- pinned in lazy-lock.json (commit it to reproduce the same setup).
local lazypath = vim.fn.stdpath("data") .. "/lazy/lazy.nvim"

if not vim.uv.fs_stat(lazypath) then
    local out = vim.fn.system({
        "git", "clone", "--filter=blob:none", "--branch=stable",
        "https://github.com/folke/lazy.nvim.git", lazypath,
    })
    if vim.v.shell_error ~= 0 then
        vim.api.nvim_echo({
            { "Failed to clone lazy.nvim:\n", "ErrorMsg" },
            { out, "WarningMsg" },
            { "\nPress any key to exit..." },
        }, true, {})
        vim.fn.getchar()
        os.exit(1)
    end
end
vim.opt.rtp:prepend(lazypath)

require("lazy").setup({
    spec = { { import = "plugins" } },
    install = { colorscheme = { "catppuccin" } }, -- theme used while installing on first start
    checker = { enabled = false },                 -- no background update checks
    change_detection = { notify = false },
})
