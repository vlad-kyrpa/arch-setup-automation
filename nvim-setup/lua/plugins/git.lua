-- Lazygit in a floating window. Needs the `lazygit` program installed.
return {
    "kdheepak/lazygit.nvim",
    dependencies = { "nvim-lua/plenary.nvim" }, -- floating window border
    cmd = {
        "LazyGit",
        "LazyGitConfig",
        "LazyGitCurrentFile",
        "LazyGitFilter",
        "LazyGitFilterCurrentFile",
    },
    keys = {
        { "<leader>gg", "<cmd>LazyGit<cr>", desc = "Lazygit" },
        { "<leader>gf", "<cmd>LazyGitFilterCurrentFile<cr>", desc = "Lazygit: current file history" },
    },
}
