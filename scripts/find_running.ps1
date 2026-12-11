# Lists BakeOff server processes (python running run.py) with when they started.
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*run.py*' } |
    Select-Object ProcessId, ParentProcessId, CreationDate, CommandLine |
    Format-List
