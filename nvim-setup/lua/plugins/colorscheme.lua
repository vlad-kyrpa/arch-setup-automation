-- One plugin per file; each returns a lazy.nvim spec. Matches the desktop theme.
return {
    "catppuccin/nvim",
    name = "catppuccin",
    lazy = false,    -- load at startup...
    priority = 1000, -- ...before other plugins
    config = function()
        require("catppuccin").setup({ flavour = "mocha" })
        vim.cmd.colorscheme("catppuccin")
    end,
}
