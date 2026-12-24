-- Generated from $name by arch-setup (themes/templates/neovim.lua). Do not edit:
-- change themes/colloid-dark.yaml and rerun ./setup.sh.
-- LazyVim plugin spec: Base16 colors through mini.base16.
return {
  { "echasnovski/mini.base16", lazy = false, priority = 1000 },
  {
    "LazyVim/LazyVim",
    opts = {
      colorscheme = function()
        require("mini.base16").setup({
          palette = {
            base00 = "$base00", base01 = "$base01", base02 = "$base02", base03 = "$base03",
            base04 = "$base04", base05 = "$base05", base06 = "$base06", base07 = "$base07",
            base08 = "$base08", base09 = "$base09", base0A = "$base0A", base0B = "$base0B",
            base0C = "$base0C", base0D = "$base0D", base0E = "$base0E", base0F = "$base0F",
          },
          use_cterm = true,
        })
        vim.g.colors_name = "colloid-dark"
      end,
    },
  },
}
