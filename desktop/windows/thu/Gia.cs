// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Stands in for EveBrain.exe while only the setup is tried (thu_bo_cai.ps1).
using System;
using System.IO;
using System.Reflection;
using System.Threading;

static class Gia {
    static void Main(string[] given) {
        if (Array.IndexOf(given, "--webview") >= 0) return; // this Windows has it
        string here = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        using (var end = new EventWaitHandle(false, EventResetMode.ManualReset, @"Local\EveGia")) {
            if (Array.IndexOf(given, "--quit") >= 0) { end.Set(); Thread.Sleep(300); end.Reset(); return; }
            string line = File.ReadAllText(Path.Combine(here, "ban.txt")).Trim() + " " + string.Join(" ", given);
            File.AppendAllText(Path.Combine(Path.GetTempPath(), "eve-gia.log"), line.Trim() + "\n");
            end.WaitOne();
            Thread.Sleep(1500); // Eve needs a moment too
        }
    }
}
