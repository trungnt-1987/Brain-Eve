// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The Job Object around Eve's server and everything it starts: they end with this program, they
//! share one memory limit and they give way to the programs the user is working in.

use crate::kept::Level;
use std::ffi::c_void;
use std::io;
use std::os::windows::io::AsRawHandle;
use std::process::Child;
use std::sync::Mutex;
use std::time::Instant;
use windows::Win32::Foundation::{CloseHandle, HANDLE};
use windows::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JobObjectBasicAccountingInformation,
    JobObjectBasicProcessIdList, JobObjectCpuRateControlInformation, JobObjectExtendedLimitInformation,
    QueryInformationJobObject, SetInformationJobObject, JOBOBJECT_BASIC_ACCOUNTING_INFORMATION,
    JOBOBJECT_CPU_RATE_CONTROL_INFORMATION, JOBOBJECT_CPU_RATE_CONTROL_INFORMATION_0,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_CPU_RATE_CONTROL, JOB_OBJECT_CPU_RATE_CONTROL_ENABLE,
    JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP, JOB_OBJECT_LIMIT_JOB_MEMORY, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    JOB_OBJECT_LIMIT_PRIORITY_CLASS,
};
use windows::Win32::System::ProcessStatus::{GetProcessMemoryInfo, PROCESS_MEMORY_COUNTERS};
use windows::Win32::System::Threading::{
    OpenProcess, BELOW_NORMAL_PRIORITY_CLASS, NORMAL_PRIORITY_CLASS, PROCESS_QUERY_LIMITED_INFORMATION,
};

/// "Tiết kiệm": never more than half of the processor, in hundredths of a percent.
const HALF: u32 = 5000;

pub struct Job {
    handle: HANDLE,
    /// The last look at the processor time: when, and how much in total (100 ns units).
    seen: Mutex<(Instant, i64)>,
}

// The handle is only closed, once, by whoever owns the Job.
unsafe impl Send for Job {}

impl Job {
    pub fn new(level: Level) -> io::Result<Self> {
        let handle = unsafe { CreateJobObjectW(None, None)? };
        let job = Self { handle, seen: Mutex::new((Instant::now(), 0)) };
        job.limit(level, level.memory())?;
        Ok(job)
    }

    pub fn add(&self, child: &Child) -> io::Result<()> {
        Ok(unsafe { AssignProcessToJobObject(self.handle, HANDLE(child.as_raw_handle()))? })
    }

    fn set<T>(&self, class: windows::Win32::System::JobObjects::JOBOBJECTINFOCLASS, value: &T) -> io::Result<()> {
        let at: *const T = value;
        Ok(unsafe { SetInformationJobObject(self.handle, class, at.cast::<c_void>(), size_of::<T>() as u32)? })
    }

    fn get<T>(&self, class: windows::Win32::System::JobObjects::JOBOBJECTINFOCLASS, value: &mut T) -> io::Result<()> {
        let at: *mut T = value;
        Ok(unsafe {
            QueryInformationJobObject(Some(self.handle), class, at.cast::<c_void>(), size_of::<T>() as u32, None)?
        })
    }

    /// Another level while Eve runs. Less memory than is in use now would end whatever asks
    /// next: that part then waits for the next start, processor and priority do not.
    pub fn change(&self, level: Level) -> io::Result<()> {
        let mut now = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        self.get(JobObjectExtendedLimitInformation, &mut now)?;
        let fits = self.used().0 * 1024 * 1024 < level.memory() as u64 * 8 / 10;
        self.limit(level, if fits { level.memory() } else { now.JobMemoryLimit.max(level.memory()) })
    }

    fn limit(&self, level: Level, memory: usize) -> io::Result<()> {
        let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limits.BasicLimitInformation.LimitFlags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_PRIORITY_CLASS;
        let priority = if level == Level::Strong { NORMAL_PRIORITY_CLASS } else { BELOW_NORMAL_PRIORITY_CLASS };
        limits.BasicLimitInformation.PriorityClass = priority.0;
        limits.JobMemoryLimit = memory;
        self.set(JobObjectExtendedLimitInformation, &limits)?;
        let rate = if level == Level::Save {
            JOBOBJECT_CPU_RATE_CONTROL_INFORMATION {
                ControlFlags: JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP,
                Anonymous: JOBOBJECT_CPU_RATE_CONTROL_INFORMATION_0 { CpuRate: HALF },
            }
        } else {
            JOBOBJECT_CPU_RATE_CONTROL_INFORMATION { ControlFlags: JOB_OBJECT_CPU_RATE_CONTROL(0), ..Default::default() }
        };
        // Not there when the computer shares its processor by session; the priority still holds.
        let _ = self.set(JobObjectCpuRateControlInformation, &rate);
        Ok(())
    }

    /// Memory in MB, and processor use since the last look, in percent of the whole computer
    /// like in Task Manager.
    pub fn used(&self) -> (u64, f64) {
        #[repr(C)]
        struct Ids {
            assigned: u32,
            listed: u32,
            ids: [usize; 256],
        }
        let mut list = Ids { assigned: 0, listed: 0, ids: [0; 256] };
        let _ = self.get(JobObjectBasicProcessIdList, &mut list);
        let count = (list.listed as usize).min(list.ids.len());
        let memory: u64 = list.ids[..count].iter().map(|id| private_bytes(*id as u32)).sum();

        let mut times = JOBOBJECT_BASIC_ACCOUNTING_INFORMATION::default();
        let _ = self.get(JobObjectBasicAccountingInformation, &mut times);
        let total = times.TotalUserTime + times.TotalKernelTime;
        let mut seen = self.seen.lock().unwrap();
        let passed = seen.0.elapsed().as_secs_f64().max(0.001);
        let cores = std::thread::available_parallelism().map_or(1, usize::from) as f64;
        let percent = (total - seen.1) as f64 / 1e7 / passed / cores * 100.0;
        *seen = (Instant::now(), total);
        (memory / (1024 * 1024), (percent.clamp(0.0, 100.0) * 10.0).round() / 10.0)
    }
}

fn private_bytes(id: u32) -> u64 {
    unsafe {
        let Ok(process) = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, id) else { return 0 };
        let mut counters = PROCESS_MEMORY_COUNTERS::default();
        let read = GetProcessMemoryInfo(process, &mut counters, size_of::<PROCESS_MEMORY_COUNTERS>() as u32);
        let _ = CloseHandle(process);
        if read.is_ok() { counters.PagefileUsage as u64 } else { 0 }
    }
}

impl Drop for Job {
    fn drop(&mut self) {
        let _ = unsafe { CloseHandle(self.handle) };
    }
}
