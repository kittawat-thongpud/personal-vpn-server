using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace PersonalVpn;

// Only the interactive user's package registrations can resolve an updated
// MSIX path. Never enumerate WindowsApps or match an executable by basename.
internal static class PackagedImage
{
    private const string Api="kernel32.dll";
    [DllImport(Api, CharSet=CharSet.Unicode, ExactSpelling=true)]
    private static extern int PackageFamilyNameFromFullName(string full,ref uint length,StringBuilder family);
    [DllImport(Api, CharSet=CharSet.Unicode, ExactSpelling=true)]
    private static extern int GetPackagesByPackageFamily(string family,ref uint count,nint names,ref uint length,nint buffer);
    [DllImport(Api, CharSet=CharSet.Unicode, ExactSpelling=true)]
    private static extern int GetPackagePathByFullName(string full,ref uint length,StringBuilder path);

    private static string? Family(string full)
    {
        uint length=256;
        var name=new StringBuilder((int)length);
        return PackageFamilyNameFromFullName(full,ref length,name)==0 ? name.ToString() : null;
    }

    private static List<string> Registered(string family)
    {
        var result=new List<string>();
        uint count=0, length=0;
        if (GetPackagesByPackageFamily(family,ref count,0,ref length,0)!=122 ||
            count is 0 or >256 || length is 0 or >65536) return result;
        nint names=Marshal.AllocHGlobal((int)count*IntPtr.Size);
        nint data=Marshal.AllocHGlobal((int)length*2);
        try
        {
            if(GetPackagesByPackageFamily(family,ref count,names,ref length,data)!=0) return result;
            for(int i=0;i<count;i++)
            {
                var full=Marshal.PtrToStringUni(Marshal.ReadIntPtr(names,i*IntPtr.Size));
                if(full==null || !string.Equals(Family(full),family,StringComparison.OrdinalIgnoreCase)) continue;
                uint size=32768;
                var path=new StringBuilder((int)size);
                if(GetPackagePathByFullName(full,ref size,path)==0 &&
                    string.Equals(Path.GetFileName(path.ToString()),full,StringComparison.OrdinalIgnoreCase))
                    result.Add(path.ToString());
            }
        }
        finally { Marshal.FreeHGlobal(data); Marshal.FreeHGlobal(names); }
        return result;
    }

    internal static string Resolve(string original,Func<string,List<string>>? lookup=null)
    {
        if(!Path.IsPathFullyQualified(original) || !original.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))
            return original;
        var programFiles=Environment.GetEnvironmentVariable("ProgramW6432") ??
            Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        string root=Path.Combine(programFiles,"WindowsApps")+Path.DirectorySeparatorChar;
        if(!original.StartsWith(root,StringComparison.OrdinalIgnoreCase) ||
            !string.Equals(Path.GetFullPath(original),original,StringComparison.OrdinalIgnoreCase)) return original;
        int end=original.IndexOf('\\',root.Length);
        if(end<0) return original;
        string full=original[root.Length..end], relative=original[(end+1)..];
        if(relative.Length==0 || relative.Contains(':') || Path.IsPathRooted(relative)) return original;
        var parts=full.Split('_');
        if(parts.Length!=5 || parts[3].Length!=0 || Family(full) is not {} family) return original;
        string? found=null;
        foreach(var folder in (lookup??Registered)(family))
        {
            var name=Path.GetFileName(folder);
            var current=name.Split('_');
            if(current.Length!=5 || current[3].Length!=0 ||
                !current[2].Equals(parts[2],StringComparison.OrdinalIgnoreCase) ||
                !family.Equals(Family(name),StringComparison.OrdinalIgnoreCase)) continue;
            string next=Path.Combine(folder,relative);
            if(!File.Exists(next)) continue;
            if(found!=null) return original;
            found=next;
        }
        return found??original;
    }
}
