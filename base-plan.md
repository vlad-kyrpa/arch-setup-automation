## **Desktop foundation**

| Package               | Purpose                                                    |
| --------------------- | ---------------------------------------------------------- |
| `xorg-server`         | X11 display server                                         |
| `xfwm4`               | Window manager and built-in compositor                     |
| `xfce4-session`       | Desktop session management                                 |
| `xfce4-settings`      | Graphical display, keyboard, mouse and appearance settings |
| `xfconf`              | Desktop configuration backend                              |
| `xfce4-panel`         | Configurable panel and system tray                         |
| `xfdesktop`           | Wallpaper and desktop management                           |
| `xfce4-notifyd`       | Desktop notifications                                      |
| `xfce4-power-manager` | Battery, brightness, lid and suspend management            |
| `xfce4-screensaver`   | Screen locking and idle management                         |
| `xfce-polkit`         | Graphical privilege elevation                              |
| `xfce4-screenshooter` | Screenshots utility                                        |

## Login

| Package | Purpose                              |
| ------- | ------------------------------------ |
| `ly`    | Login and desktop session management |

| Service              | Action  |
| -------------------- | ------- |
| `ly@tty2.service`    | Enable  |
| `getty@tty2.service` | Disable |

| Configuration        | Purpose                  |
| -------------------- | ------------------------ |
| `/etc/ly/config.ini` | Appearance and behaviour |

## **Audio and microphone**

| Package                   | Purpose                                         | Requirement        |
| ------------------------- | ----------------------------------------------- | ------------------ |
| `pipewire`                | Multimedia processing server                    | Essential          |
| `pipewire-audio`          | Audio support for PipeWire                      | Essential          |
| `pipewire-pulse`          | PulseAudio application compatibility            | Essential          |
| `pipewire-alsa`           | ALSA application compatibility                  | Recommended        |
| `wireplumber`             | Audio session and device management             | Essential          |
| `pavucontrol`             | Graphical audio and microphone configuration    | Recommended        |
| `xfce4-pulseaudio-plugin` | XFCE panel volume controls                      | Optional           |
| `alsa-ucm-conf`           | Hardware-specific audio profiles                | Recommended        |
| `sof-firmware`            | Firmware for supported laptop audio controllers | Hardware-dependent |

### **User services**

| Service                 | Purpose                                 | Activation |
| ----------------------- | --------------------------------------- | ---------- |
| `pipewire.socket`       | Multimedia server activation            | Automatic  |
| `pipewire-pulse.socket` | PulseAudio-compatible server activation | Automatic  |
| `wireplumber.service`   | Audio session management                | Automatic  |

## **Network**

| Package                  | Purpose                                  |
| ------------------------ | ---------------------------------------- |
| `networkmanager`         | Wi-Fi, Ethernet and VPN management       |
| `network-manager-applet` | Graphical network tray controls          |

### **System services**

| Service                  | Action |
| ------------------------ | ------ |
| `NetworkManager.service` | Enable |

## **Bluetooth**

## **Bluetooth**

| Package       | Purpose                                                   | Requirement |
| ------------- | --------------------------------------------------------- | ----------- |
| `bluez`       | Core Bluetooth subsystem and daemon                       | Essential   |
| `bluez-utils` | Command-line pairing, management and diagnostics          | Recommended |
| `blueman`     | Graphical device pairing, configuration and tray controls | Recommended |

### **System services**

| Service             | Action |
| ------------------- | ------ |
| `bluetooth.service` | Enable |

## **Webcam**

| Package     | Purpose                                         |
| ----------- | ----------------------------------------------- |
| `v4l-utils` | Camera detection, diagnostics and configuration |

## **Desktop integration**

| Package                  | Purpose                                              |
| ------------------------ | ---------------------------------------------------- |
| `xdg-desktop-portal`     | Standard desktop integration API                     |
| `xdg-desktop-portal-gtk` | GTK portal implementation                            |
| `xdg-utils`              | Default applications and MIME associations           |
| `gvfs`                   | Virtual filesystem and removable storage integration |
| `gvfs-mtp`               | Android device file access                           |
| `udisks2`                | Storage device management                            |
| `upower`                 | Battery and power information                        |
| `libsecret`              | Application credential storage API                   |

## **Fonts and appearance**

| Package              | Purpose                                  |
| -------------------- | ---------------------------------------- |
| `noto-fonts`         | General-purpose fonts                    |
| `noto-fonts-emoji`   | Emoji support                            |
| `noto-fonts-cjk`     | Chinese, Japanese and Korean fonts       |
| `adwaita-icon-theme` | Standard GTK icons                       |
| `qt5ct`              | Qt5 application appearance configuration |
| `qt6ct`              | Qt6 application appearance configuration |

```bash
# Default interface font
xfconf-query -c xsettings \
  -p /Gtk/FontName \
  -n -t string -s "Noto Sans Mono 10"

# Default monospace font
xfconf-query -c xsettings \
  -p /Gtk/MonospaceFontName \
  -n -t string -s "Noto Sans Mono 10"

# Window title font
xfconf-query -c xfwm4 \
  -p /general/title_font \
  -n -t string -s "Noto Sans Mono 10"
```

## **System services**

```
sudo systemctl enable NetworkManager.service
sudo systemctl enable bluetooth.service
sudo systemctl enable ly@tty2.service
sudo systemctl disable getty@tty2.service
```

Check:
```
systemctl --user is-enabled \
  pipewire.socket \
  pipewire-pulse.socket \
  wireplumber.service
```

Enable if necessary
```
systemctl --user enable --now \
  pipewire.socket \
  pipewire-pulse.socket \
  wireplumber.service
```

## Applications

### **AUR support**

Install Yay and the required build tools.

```bash
sudo pacman -S --needed base-devel git

git clone https://aur.archlinux.org/yay-bin.git
cd yay-bin
makepkg -si
```

Run `makepkg` as a regular user, not root.

### **Multimedia**

| Package           | Purpose                                |
| ----------------- | -------------------------------------- |
| `vlc`             | Media player                           |
| `vlc-plugins-all` | Comprehensive codec and format support |
| `imv`             | Minimal image viewer                   |
| `obs-studio`      | Screen recording and streaming         |
| `ffmpeg`          | Multimedia conversion and processing   |
| `audacity`        |	Audio recording                        |
| `kdenlive`        |	Video editing                          |
| `easyeffects`	    |Real-time system-wide audio effects     |

### **Communication and browsing**

| Package            | Source   |
| ------------------ | -------- |
| `telegram-desktop` | Official |
| `discord`          | Official |
| `brave-bin`        | AUR      |

### **Desktop utilities**

| Package           | Purpose                          |
| ----------------- | -------------------------------- |
| `nemo`            | File manager                     |
| `alacritty`       | GPU-accelerated terminal         |
| `rofi`            | Application and command launcher |
| `file-roller`     | Archive manager                  |
| `nemo-fileroller` | Archive integration for Nemo     |
| `7zip`            | Archive support                  |
| `unzip`           | ZIP extraction                   |

### **Development**

| Package                   | Purpose                     |
| ------------------------- | --------------------------- |
| `git`                     | Version control             |
| `neovim`                  | Text and code editor        |
| `lazygit`                 | Terminal Git interface      |
| `ripgrep`                 | Fast text search            |
| `fd`                      | Fast file search            |
| `tree-sitter-cli`         | Syntax parser tooling       |
| `nodejs`                  | JavaScript runtime          |
| `npm`                     | JavaScript package manager  |
| `ttf-jetbrains-mono-nerd` | Font with development icons |

### LazyVim

Install LazyVim on a fresh configuration:

```bash
git clone https://github.com/LazyVim/starter ~/.config/nvim
rm -rf ~/.config/nvim/.git
```

Launch `nvim` to initialize plugins.

### **AI coding tools**

**Claude Code**

Install using the [official native installer](https://code.claude.com/docs/en/setup?utm_source=chatgpt.com):

```bash
curl -fsSL https://claude.ai/install.sh | bash
```

Launch:

```bash
claude
```

**Codex CLI**

```bash
npm install -g @openai/codex
```

Launch:

```bash
codex
```

Use a user-owned npm installation prefix to avoid requiring root privileges.

### **Terminal session management**

| Package | Purpose                                                               |
| ------- | --------------------------------------------------------------------- |
| `tmux`  | Multiple terminal sessions, tabs, split panes and persistent sessions |

Alacritty + tmux is a better starting point than tightly coupling AI tools to Neovim. You can run multiple coding agents alongside your editor and reconnect to existing sessions.

### **Docker**

| Package          | Purpose                                |
| ---------------- | -------------------------------------- |
| `docker`         | Container engine                       |
| `docker-compose` | Multi-container application management |
| `docker-buildx`  | Extended image building functionality  |
| `lazydocker`     | Terminal interface for Docker          |

**lazydocker 0.25.2-1 (x86_64)**

Enable Docker:

```bash
sudo systemctl enable --now docker.service
```

Allow Docker access without `sudo`:

```bash
sudo usermod -aG docker "$USER"
```

Log out and back in afterward. Note that Docker group membership grants effectively root-level privileges.

### **ZenNotes**

ZenNotes provides an official native Arch package through [GitHub Releases](https://github.com/ZenNotes/zennotes/releases/latest?utm_source=chatgpt.com).

Download the latest `linux-x86_64.pacman` release and install:

```bash
sudo pacman -U ZenNotes-*-linux-x86_64.pacman
```

Alternatively, the developers maintain an AUR installation option:

```bash
yay -S zennotes-bin
```

ZenNotes also provides MCP integration with Claude Code and Codex.&#x20;
