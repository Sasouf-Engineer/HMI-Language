@echo off
title HMI Language Test
echo Starting HMI Language Test GUI...
python gui.py
if errorlevel 1 (
    echo.
    echo ERROR: Could not start GUI. Make sure Python is installed.
    pause
)
