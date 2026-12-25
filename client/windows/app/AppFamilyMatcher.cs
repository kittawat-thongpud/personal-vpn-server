using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Management;
using System.Threading;

namespace PersonalVpn;

internal readonly record struct ProcessBirth(int Pid, long Created);
internal sealed record OpenImage(ProcessBirth Key, int ParentPid, string Path, string DisplayName, int Session)
{
    internal string Directory => System.IO.Path.GetDirectoryName(Path)!;
}

// Identical basenames and reused PIDs must never convey an existing decision.
// A parent exit does not undo an already established relationship.
internal sealed class AppFamilyMatcher
{
    internal static readonly StringComparer Paths=StringComparer.OrdinalIgnoreCase;
    private readonly Dictionary<int,OpenImage> live = new();
    private readonly Dictionary<ProcessBirth,string> owners = new();
    internal string? Start(OpenImage image, IReadOnlySet<string> roots)
    {
        if(live.TryGetValue(image.Key.Pid,out var old))
        {
            if(old.Key.Created>image.Key.Created) return null;
            if(old.Key==image.Key && owners.TryGetValue(old.Key,out var known)) return known;
            owners.Remove(old.Key);
        }
        live[image.Key.Pid]=image;
        if(roots.Contains(image.Path)) return owners[image.Key]=image.Path;
        if(live.TryGetValue(image.ParentPid,out var parent) && parent.Key.Created<image.Key.Created &&
            owners.TryGetValue(parent.Key,out var owner)) return owners[image.Key]=owner;
        return null;
    }
    internal void Stop(ProcessBirth key)
    {
        if(live.TryGetValue(key.Pid,out var current) && current.Key==key) live.Remove(key.Pid);
        owners.Remove(key);
    }

    internal static void Validate(TunnelPolicy policy)
    {
        if(!policy.Entries.Any(e=>e.ParentImage!=null || e.IncludeFamily)) return;
        var families=policy.Entries.Where(e=>e.IncludeFamily).ToDictionary(e=>e.Value,Paths);
        foreach(var rule in policy.Entries)
        {
            if(rule.ParentImage is not {} p) continue;
            if(rule.IncludeFamily || !families.TryGetValue(p,out var root) || rule.Action!=root.Action)
                throw new InvalidOperationException("A helper cannot override its family.");
        }
    }

    // Resolve in the caller's account, before changing a running session.
    // Keep unrelated, absent plain Bypass paths intact for removable disks.
    internal static int RefreshInstalledPaths(TunnelPolicy policy,CancellationToken cancel)
    {
        if (policy.Mode=="Disabled") return 0;
        var changes=new List<(TunnelException Entry,string Path)>();
        var paths=new HashSet<string>(Paths);
        foreach(var rule in policy.Entries.Where(e=>e.ParentImage==null))
        {
            cancel.ThrowIfCancellationRequested();
            var path=PackagedImage.Resolve(rule.Value);
            if(!paths.Add(path))
                throw new AppRuleFailure("Two rules refer to the same updated app. Remove the duplicate in App Tunnel.",path);
            if((rule.IncludeFamily || rule.Action=="TunnelOnly") && !File.Exists(path))
                throw new AppRuleFailure($"Cannot find {Path.GetFileName(path)}. In App Tunnel, edit the rule and choose the installed .exe again. No changes applied.",path);
            if(!Paths.Equals(path,rule.Value)) changes.Add((rule,path));
        }
        foreach(var (entry,path) in changes) entry.Value=path;
        return changes.Count;
    }

    internal static void Prepare(TunnelPolicy policy,CancellationToken cancel)
    {
        if(policy.Mode=="Disabled") return;
        var configured=policy.Entries.Where(e=>e.ParentImage==null).ToArray();
        var entries=configured.ToDictionary(e=>e.Value,Paths);
        var roots=configured.Where(e=>e.IncludeFamily).ToDictionary(e=>e.Value,Paths);
        var ids=new HashSet<string>(roots.Keys,Paths);
        if(roots.Count==0) return;
        void Add(TunnelException root,string image)
        {
            cancel.ThrowIfCancellationRequested();
            if(entries.TryGetValue(image,out var prior))
            {
                if(prior.Action!=root.Action || prior.ParentImage!=null && !Paths.Equals(prior.ParentImage,root.Value))
                    throw new AppRuleFailure($"Helper conflict between {Path.GetFileName(root.Value)} and {Path.GetFileName(prior.ParentImage??prior.Value)}. Check both rules or choose a narrower app folder.",root.Value,prior.ParentImage??prior.Value);
                return;
            }
            if(entries.Count>=500) throw new AppRuleFailure("Family exceeds the 500 image limit. Choose a narrower app folder.",root.Value);
            entries.Add(image,new TunnelException{Kind="App",Value=image,ParentImage=root.Value,Action=root.Action});
        }
        foreach(var root in roots.Values)
        {
            string folder=Path.GetDirectoryName(Path.GetFullPath(root.Value))!;
            try
            {
                if(Path.GetPathRoot(folder)==folder || folder.StartsWith(@"\\",StringComparison.Ordinal) ||
                    (File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0 ||
                    new[]{Environment.SpecialFolder.Windows,Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86,
                        Environment.SpecialFolder.UserProfile,Environment.SpecialFolder.LocalApplicationData}
                        .Any(f=>Paths.Equals(folder,Environment.GetFolderPath(f))))
                    throw new AppRuleFailure("Select a dedicated local installation directory.",root.Value);
                var options=new System.IO.EnumerationOptions{RecurseSubdirectories=true, IgnoreInaccessible=false,AttributesToSkip=FileAttributes.ReparsePoint};
                foreach(string image in Directory.EnumerateFiles(folder,"*.exe",options).OrderBy(p=>p,Paths)) Add(root,image);
            }
            catch(Exception e) when (e is IOException or UnauthorizedAccessException)
            {
                throw new AppRuleFailure($"Cannot read all helpers for {Path.GetFileName(root.Value)}. Choose the installed .exe again or check folder access. No changes applied.",root.Value);
            }
        }
        var matcher=new AppFamilyMatcher();
        foreach(var item in LiveProcessDiscovery.Snapshot().OrderBy(x=>x.Key.Created))
        {
            string? parent=matcher.Start(item,ids);
            // Never extend a Bypass exception to an unrelated shared binary
            // outside the declared installation folder.
            if(parent!=null && (roots[parent].Action is "TunnelOnly" or "Block")) Add(roots[parent],item.Path);
        }
        policy.Entries=entries.Values.ToList();
        Policy.ValidateTunnel(policy,true);
    }
}

// WMI projects the kernel trace events through ProcessStartTrace/StopTrace.
// Subscribe before the first snapshot. A stop cannot remove a newer PID.
internal sealed class LiveProcessDiscovery : IDisposable
{
    private readonly List<FileSystemWatcher> folders=new();
    private readonly ManagementEventWatcher start=new("SELECT * FROM Win32_ProcessStartTrace");
    private readonly ManagementEventWatcher stop=new("SELECT * FROM Win32_ProcessStopTrace");
    private readonly object gate=new();
    private readonly Dictionary<int,OpenImage> images=new();
    private readonly AppFamilyMatcher matcher=new();
    private readonly HashSet<string> roots;
    private readonly Action<OpenImage,string?> changed;
    private bool disposed;

    internal LiveProcessDiscovery(IEnumerable<string> parents,Action<OpenImage,string?> notify)
    {
        roots=new(parents,AppFamilyMatcher.Paths);
        changed=notify;
        start.EventArrived+=OnStart;
        stop.EventArrived+=OnStop;
        try { start.Start(); stop.Start(); Repair(); }
        catch { Dispose(); throw; }
    }

    private static OpenImage? Read(int pid,int parent)
    {
        try
        {
            using var p=Process.GetProcessById(pid);
            var birth=p.StartTime.ToUniversalTime().ToFileTimeUtc();
            string? image=p.MainModule?.FileName;
            if(image==null || !image.EndsWith(".exe",StringComparison.OrdinalIgnoreCase) || p.HasExited) return null;
            return new(new(pid,birth),parent,image,p.ProcessName,p.SessionId);
        }
        catch(Exception e) when(e is InvalidOperationException or System.ComponentModel.Win32Exception or ArgumentException or NotSupportedException) { return null; }
    }
    internal static List<OpenImage> Snapshot()
    {
        var result=new List<OpenImage>();
        using var searcher=new ManagementObjectSearcher("SELECT ProcessId,ParentProcessId,CreationDate FROM Win32_Process");
        using var rows=searcher.Get();
        foreach(ManagementObject row in rows)
        using(row)
        {
            var item=Read(Convert.ToInt32(row["ProcessId"]),Convert.ToInt32(row["ParentProcessId"]));
            if(item==null || row["CreationDate"] is not string created) continue;
            long observed=ManagementDateTimeConverter.ToDateTime(created).ToUniversalTime().ToFileTimeUtc();
            if(Math.Abs(item.Key.Created-observed)<10) result.Add(item);
        }
        return result;
    }
    internal void ObserveInstall(string executable,Action<string> onNew,Action onLoss)
    {
        string directory=Path.GetDirectoryName(Path.GetFullPath(executable))!;
        if(directory.StartsWith(@"\\",StringComparison.Ordinal) || directory==Path.GetPathRoot(directory) ||
            directory.AsSpan(2).Contains(':')) throw new InvalidOperationException("Local app folder required.");
        for(var dir=new DirectoryInfo(directory);dir!=null;dir=dir.Parent)
            if((dir.Attributes&FileAttributes.ReparsePoint)!=0) throw new InvalidOperationException("Choose a local directory without links.");
        var watcher=new FileSystemWatcher(directory)
        {
            Filter="*.exe",IncludeSubdirectories=true,NotifyFilter=NotifyFilters.FileName,
            InternalBufferSize=64*1024
        };
        folders.Add(watcher);
        void Protect(string path)
        {
            if(!path.EndsWith(".exe",StringComparison.OrdinalIgnoreCase) || !path.StartsWith(directory+"\\",StringComparison.OrdinalIgnoreCase)) return;
            try { onNew(path); } catch(Exception) { onLoss(); }
        }
        watcher.Created+=(_,e)=>Protect(e.FullPath);
        watcher.Renamed+=(_,e)=>Protect(e.FullPath);
        watcher.Error+=(_,_)=>onLoss();
        watcher.EnableRaisingEvents=true;
    }
    internal void Repair()
    {
        foreach(var image in Snapshot().OrderBy(x=>x.Key.Created)) Record(image);
    }
    private void Record(OpenImage image)
    {
        string? owner;
        lock(gate)
        {
            if(disposed || (images.TryGetValue(image.Key.Pid,out var seen) && seen.Key.Created>=image.Key.Created)) return;
            images[image.Key.Pid]=image;
            owner=matcher.Start(image,roots);
        }
        changed(image,owner);
    }
    private void OnStart(object sender,EventArrivedEventArgs args)
    {
        var e=args.NewEvent;
        int parent=Convert.ToInt32(e["ParentProcessID"]);
        long observed=Convert.ToInt64(e["TIME_CREATED"]);
        var item=Read(Convert.ToInt32(e["ProcessID"]),parent);
        if(item==null || item.Key.Created>observed) return;
        if(roots.Count>0 && Read(parent,0) is {} prior && prior.Key.Created<item.Key.Created && roots.Contains(prior.Path))
            Record(prior);
        Record(item);
    }
    private void OnStop(object sender,EventArrivedEventArgs args)
    {
        int pid=Convert.ToInt32(args.NewEvent["ProcessID"]);
        long observed=Convert.ToInt64(args.NewEvent["TIME_CREATED"]);
        lock(gate)
        {
            if(!images.TryGetValue(pid,out var item) || item.Key.Created>observed) return;
            matcher.Stop(item.Key);
            images.Remove(pid);
        }
    }
    public void Dispose()
    {
        lock(gate) disposed=true;
        foreach(var item in folders) item.Dispose();
        start.Dispose(); stop.Dispose();
    }
}
