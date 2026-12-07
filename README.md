setup so far

sudo pacman -S --needed \
 xorg-server \
 xfce4 xfce4-goodies \
 lightdm lightdm-gtk-greeter \
 pipewire pipewire-pulse wireplumber \
 pavucontrol \
 network-manager-applet \
 bluez bluez-utils blueman \
 kitty rofi

sudo systemctl enable lightdm NetworkManager bluetooth

sudo systemctl start lightdm

sudo systemctl set-default graphical.target

xfconf-query -c xfce4-keyboard-shortcuts \
 -p '/commands/custom/<Super>space' \
 -n -t string -s 'rofi -show drun'

sudo pacman -S --needed base-devel git
git clone https://aur.archlinux.org/yay-bin.git /tmp/yay-bin
cd /tmp/yay-bin
makepkg -si
cd /tmp
rm -rf /tmp/yay-bin

yay -S --needed --noconfirm brave-bin

#!/usr/bin/env bash
set -euo pipefail

# Network and Bluetooth packages

sudo pacman -S --needed \
 networkmanager \
 network-manager-applet \
 wpa_supplicant \
 bluez \
 bluez-utils \
 blueman

# Enable and start services

sudo systemctl enable --now NetworkManager
sudo systemctl enable --now bluetooth

# Font

mkdir -p ~/.local/share/fonts/DM-Mono

git clone --depth 1 \
 https://github.com/googlefonts/dm-mono.git \
 /tmp/dm-mono

find /tmp/dm-mono -name '\*.ttf' \
 -exec cp {} ~/.local/share/fonts/DM-Mono/ \;

fc-cache -fv

fc-list | grep "DM Mono"

# Configure terminal

mkdir -p ~/.config/kitty
nano ~/.config/kitty/kitty.conf

font_family DM Mono
font_size 12.0

window_padding_width 10
background_opacity 1.0

cursor_shape block

# Apply theme

kitten themes --reload-in=all Catppuccin-Mocha

# XFCE theme

yay -S --needed catppuccin-gtk-theme-mocha

sudo pacman -S --needed papirus-icon-theme

xfconf-query -c xsettings \
 -p /Gtk/FontName -s "DM Mono 10"

xfconf-query -c xsettings \
 -p /Gtk/MonospaceFontName -s "DM Mono 11"

xfconf-query -c xsettings \
 -p /Net/IconThemeName -s "Papirus-Dark"

---

# UI theme

xfconf-query -c xsettings \
 -p /Net/ThemeName -s "Catppuccin-Mocha-Standard-Mauve-Dark"

# UI font

xfconf-query -c xsettings \
 -p /Gtk/FontName -s "DM Mono 10"

# Monospace font

xfconf-query -c xsettings \
 -p /Gtk/MonospaceFontName -s "DM Mono 11"

# Icons

xfconf-query -c xsettings \
 -p /Net/IconThemeName -s "Papirus-Dark"

# Dark mode preference

xfconf-query -c xsettings \
 -p /Gtk/ApplicationPreferDarkTheme \
 -n -t bool -s true

# Window decorations

xfconf-query -c xfwm4 \
 -p /general/theme \
 -s "Catppuccin-Mocha-Standard-Mauve-Dark"

ls /usr/share/themes
ls ~/.local/share/themes

xfconf-query -l

xfconf-query -c xsettings -lv
xfconf-query -c xfwm4 -lv
xfconf-query -c xfce4-panel -lv
