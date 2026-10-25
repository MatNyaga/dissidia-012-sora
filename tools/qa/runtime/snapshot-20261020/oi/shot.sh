#!/bin/sh
id=$(xwininfo -root -tree | grep "duodecim" | head -1 | awk '{print $1}')
import -window "$id" "$1" && convert "$1" -resize 600x "${1%.png}_s.png"
