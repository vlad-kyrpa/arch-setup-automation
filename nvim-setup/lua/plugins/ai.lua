-- AI coding assistants. Needs the `claude` and `codex` CLIs on PATH.
return {
    -- Claude Code: IDE integration (same protocol as the VS Code extension).
    -- Claude sees the current file/selection; its edits open as diffs
    -- (:w accepts, :q rejects). Keys: <leader>a...
    {
        "coder/claudecode.nvim",
        dependencies = { "folke/snacks.nvim" },
        config = true,
        cmd = {
            "ClaudeCode", "ClaudeCodeFocus", "ClaudeCodeSelectModel", "ClaudeCodeAdd",
            "ClaudeCodeSend", "ClaudeCodeTreeAdd", "ClaudeCodeStatus", "ClaudeCodeStart",
            "ClaudeCodeStop", "ClaudeCodeOpen", "ClaudeCodeClose", "ClaudeCodeDiffAccept",
            "ClaudeCodeDiffDeny", "ClaudeCodeCloseAllDiffs",
        },
        keys = {
            { "<leader>ac", "<cmd>ClaudeCode<cr>", desc = "Claude: toggle" },
            { "<leader>af", "<cmd>ClaudeCodeFocus<cr>", desc = "Claude: focus" },
            { "<leader>ar", "<cmd>ClaudeCode --resume<cr>", desc = "Claude: resume session" },
            { "<leader>aC", "<cmd>ClaudeCode --continue<cr>", desc = "Claude: continue last session" },
            { "<leader>am", "<cmd>ClaudeCodeSelectModel<cr>", desc = "Claude: select model" },
            { "<leader>ab", "<cmd>ClaudeCodeAdd %<cr>", desc = "Claude: add current file" },
            { "<leader>as", "<cmd>ClaudeCodeSend<cr>", mode = "v", desc = "Claude: send selection" },
            { "<leader>aa", "<cmd>ClaudeCodeDiffAccept<cr>", desc = "Claude: accept diff" },
            { "<leader>ad", "<cmd>ClaudeCodeDiffDeny<cr>", desc = "Claude: reject diff" },
        },
    },

    -- Codex: runs the Codex CLI in a terminal split and sends it context.
    -- Copilot "next edit suggestions" are disabled, so no Copilot is needed.
    -- Keys: <leader>o...
    {
        "folke/sidekick.nvim",
        opts = {
            nes = { enabled = false },
        },
        keys = {
            {
                "<leader>oo",
                function() require("sidekick.cli").toggle({ name = "codex", focus = true }) end,
                desc = "Codex: toggle",
            },
            {
                "<leader>ot",
                function() require("sidekick.cli").send({ msg = "{this}" }) end,
                mode = { "n", "x" },
                desc = "Codex: send cursor position / selection",
            },
            {
                "<leader>of",
                function() require("sidekick.cli").send({ msg = "{file}" }) end,
                desc = "Codex: send current file",
            },
            {
                "<leader>ov",
                function() require("sidekick.cli").send({ msg = "{selection}" }) end,
                mode = { "x" },
                desc = "Codex: send selection",
            },
            {
                "<leader>op",
                function() require("sidekick.cli").prompt() end,
                mode = { "n", "x" },
                desc = "Codex: pick a prompt",
            },
            {
                "<leader>od",
                function() require("sidekick.cli").close() end,
                desc = "Codex: close session",
            },
        },
    },
}
