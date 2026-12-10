#!/usr/bin/env bash
set -euo pipefail

backup="$HOME/.local/state/taller/ventanas/$(date +%Y%m%d-%H%M%S)"
install -dm700 "$backup"
for file in kwinrc kwinrulesrc; do
    if [[ -f "$HOME/.config/$file" ]]; then cp -a "$HOME/.config/$file" "$backup/"; fi
done

kwriteconfig6 --file kwinrc --group Windows --key FocusPolicy FocusFollowsMouse
kwriteconfig6 --file kwinrc --group Windows --key DelayFocusInterval 150
kwriteconfig6 --file kwinrc --group Windows --key AutoRaise --type bool false
rule="taller-ventanas-translucidas"
order=$(kreadconfig6 --file kwinrulesrc --group General --key Order)
if [[ ",$order," != *",$rule,"* ]]; then
    kwriteconfig6 --file kwinrulesrc --group General --key Order "${order:+$order,}$rule"
fi
kwriteconfig6 --file kwinrulesrc --group "$rule" --key Description 'Taller · Opacidad según el foco'
kwriteconfig6 --file kwinrulesrc --group "$rule" --key types 289
kwriteconfig6 --file kwinrulesrc --group "$rule" --key wmclassmatch 0
kwriteconfig6 --file kwinrulesrc --group "$rule" --key opacityactive 100
kwriteconfig6 --file kwinrulesrc --group "$rule" --key opacityactiverule 2
kwriteconfig6 --file kwinrulesrc --group "$rule" --key opacityinactive 88
kwriteconfig6 --file kwinrulesrc --group "$rule" --key opacityinactiverule 2

effect=kwin4_effect_shapecorners
supported=$(qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.isEffectSupported "$effect" 2>/dev/null || true)
if [[ "$supported" == true ]]; then
    cfg=(kwriteconfig6 --file kwinrc --group Round-Corners)
    "${cfg[@]}" --key Size 12
    "${cfg[@]}" --key InactiveCornerRadius 12
    "${cfg[@]}" --key UseNativeDecorationShadows true
    "${cfg[@]}" --key OutlineColor 202,159,107
    "${cfg[@]}" --key InactiveOutlineColor 134,105,73
    "${cfg[@]}" --key ActiveOutlineUseCustom true
    "${cfg[@]}" --key InactiveOutlineUseCustom true
    "${cfg[@]}" --key OutlineThickness 2
    "${cfg[@]}" --key InactiveOutlineThickness 1.5
    "${cfg[@]}" --key DisableOutlineMaximize true
    "${cfg[@]}" --key DisableOutlineFullScreen true
    kwriteconfig6 --file kwinrc --group Plugins --key "${effect}Enabled" --type bool true
fi
qdbus6 org.kde.KWin /KWin org.kde.KWin.reconfigure
printf 'Configuración anterior: %s\n' "$backup"
