@echo off
title MyRemoteHub Uninstaller
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoExit','-ExecutionPolicy','Bypass','-File','\"%~dp0scripts\uninstall_all.ps1\"'"
