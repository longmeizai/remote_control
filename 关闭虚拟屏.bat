@echo off
title Close Virtual Display
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy','Bypass','-File','\"%~dp0scripts\vdisplay_ctl.ps1\"','-Action','off'"
