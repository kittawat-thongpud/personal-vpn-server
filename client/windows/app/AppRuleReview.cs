using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;

namespace PersonalVpn;

// These identifiers are only for the local editor, never exported to Inspector.
internal sealed class AppRuleFailure : InvalidOperationException
{
    internal string[] Images { get; }
    internal AppRuleFailure(string message,params string[] images) : base(message) => Images=images;
}

internal sealed record AppRuleReview(string Image,string? Issue)
{
    // Fast, read-only checks on the configured paths. Never walk installation
    // trees or query running processes on each render. Apply does the full scan.
    internal static Dictionary<TunnelException,AppRuleReview> Inspect(
        TunnelException[] rules,AppRuleFailure? failure,CancellationToken cancel)
    {
        var result=new Dictionary<TunnelException,AppRuleReview>();
        var owners=new Dictionary<string,TunnelException>(AppFamilyMatcher.Paths);
        var installed=new List<TunnelException>();
        void Mark(TunnelException entry,string issue) =>
            result[entry]=result[entry] with { Issue=issue };
        foreach(var entry in rules)
        {
            cancel.ThrowIfCancellationRequested();
            string path=entry.Value;
            try
            {
                path=PackagedImage.Resolve(path);
                result[entry]=new(path,null);
                if(!owners.TryAdd(path,entry))
                {
                    var message="Two rules point to this app. Edit or remove the duplicate.";
                    Mark(entry,message);
                    Mark(owners[path],message);
                }
                if(path.StartsWith(@"\\",StringComparison.Ordinal) || !File.Exists(path))
                {
                    Mark(entry, "App file missing or inaccessible. Choose the installed .exe or remove this rule.");
                    continue;
                }
                installed.Add(entry);
            }
            catch(Exception e) when(e is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
            {
                result[entry]=new(entry.Value,"Cannot read this app path. Choose the installed .exe again.");
            }
        }
        foreach(var root in installed.Where(r=>r.IncludeFamily))
        {
            cancel.ThrowIfCancellationRequested();
            var folder=Path.GetDirectoryName(result[root].Image)+Path.DirectorySeparatorChar;
            foreach(var other in installed)
            {
                if(other.Action==root.Action || !result[other].Image.StartsWith(folder,StringComparison.OrdinalIgnoreCase)) continue;
                Mark(root,$"Includes {Path.GetFileName(result[other].Image)} with a different action. Match the actions or turn off Include installed helpers.");
                Mark(other,$"Included by {Path.GetFileName(result[root].Image)} with a different action. Check both rules.");
            }
        }
        if(failure!=null)
            foreach(var entry in rules)
                if(failure.Images.Contains(result[entry].Image,AppFamilyMatcher.Paths) ||
                   failure.Images.Contains(entry.Value,AppFamilyMatcher.Paths))
                    Mark(entry,failure.Message);
        return result;
    }
}
