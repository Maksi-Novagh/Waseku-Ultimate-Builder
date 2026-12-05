// Static ECMA-335 metadata inspector. Never loads or executes examined DLLs.
// The pinned MelonLoader v0.7.3 uses assembly MelonInfo, MelonMod/MelonPlugin
// base classes, and a separate Plugins load phase preceding the Mods phase.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Text.Json;

internal static class Program
{
    private static string TypeName(MetadataReader md, EntityHandle handle)
    {
        if (handle.IsNil) return "";
        if (handle.Kind == HandleKind.TypeReference)
        {
            var tr = md.GetTypeReference((TypeReferenceHandle)handle);
            return md.GetString(tr.Namespace) + "." + md.GetString(tr.Name);
        }
        if (handle.Kind == HandleKind.TypeDefinition)
        {
            var td = md.GetTypeDefinition((TypeDefinitionHandle)handle);
            return md.GetString(td.Namespace) + "." + md.GetString(td.Name);
        }
        return "";
    }

    private static string AttributeName(MetadataReader md, CustomAttribute att)
    {
        EntityHandle owner = default;
        if (att.Constructor.Kind == HandleKind.MemberReference)
            owner = md.GetMemberReference((MemberReferenceHandle)att.Constructor).Parent;
        else if (att.Constructor.Kind == HandleKind.MethodDefinition)
            owner = md.GetMethodDefinition((MethodDefinitionHandle)att.Constructor).GetDeclaringType();
        return TypeName(md, owner);
    }

    private static bool DerivesFrom(MetadataReader md, TypeDefinitionHandle handle, string baseName)
    {
        // Only a type's local inheritance chain is visible in the DLL. If it
        // inherits from another *external* wrapper type, report unknown.
        var seen = new HashSet<TypeDefinitionHandle>();
        while (!handle.IsNil && seen.Add(handle))
        {
            var baseHandle = md.GetTypeDefinition(handle).BaseType;
            if (TypeName(md, baseHandle) == "MelonLoader." + baseName) return true;
            if (baseHandle.Kind != HandleKind.TypeDefinition) return false;
            handle = (TypeDefinitionHandle)baseHandle;
        }
        return false;
    }

    private static object Inspect(string filename)
    {
        using var file = new FileStream(filename, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
        using var pe = new PEReader(file);
        if (!pe.HasMetadata) throw new InvalidDataException("NOT_DOTNET_ASSEMBLY");
        var md = pe.GetMetadataReader();
        if (!md.IsAssembly) throw new InvalidDataException("NOT_DOTNET_ASSEMBLY");
        var assembly = md.GetAssemblyDefinition();
        var assemblyName = md.GetString(assembly.Name);
        var attributes = assembly.GetCustomAttributes()
            .Select(h => AttributeName(md, md.GetCustomAttribute(h))).ToHashSet();
        var oldMod = attributes.Contains("MelonLoader.MelonModInfoAttribute");
        var oldPlugin = attributes.Contains("MelonLoader.MelonPluginInfoAttribute");
        var hasMelonInfo = attributes.Contains("MelonLoader.MelonInfoAttribute");
        var matched = new List<string>();
        var addonTypes = new List<string>();
        foreach (var handle in md.TypeDefinitions)
        {
            var type = md.GetTypeDefinition(handle);
            if ((type.Attributes & System.Reflection.TypeAttributes.Abstract) != 0) continue;
            var typeName = TypeName(md, handle);
            var isPlugin = DerivesFrom(md, handle, "MelonPlugin");
            var isMod = DerivesFrom(md, handle, "MelonMod");
            if (isPlugin || isMod)
            {
                matched.Add(isPlugin ? "plugin" : "mod");
                addonTypes.Add(typeName);
            }
        }
        var unique = matched.Distinct().ToArray();
        // The single MelonInfo may name one type. More than one Melon
        // cannot be assigned a reliable load phase without parsing the
        // attribute argument payload; reject instead of guessing.
        var category = "unknown";
        if (unique.Length == 1 && matched.Count == 1 &&
            (hasMelonInfo || (unique[0] == "mod" && oldMod) ||
             (unique[0] == "plugin" && oldPlugin)))
            category = unique[0];
        else if (unique.Length > 1 || matched.Count > 1)
            category = "ambiguous";
        var refs = md.AssemblyReferences
            .Select(h => md.GetString(md.GetAssemblyReference(h).Name))
            .OrderBy(x => x, StringComparer.Ordinal).ToArray();
        return new {
            result = "PASS",
            assembly_name = assemblyName,
            classification = category,
            melon_info_attribute = hasMelonInfo,
            legacy_attribute = oldMod || oldPlugin,
            matched_type_names = addonTypes,
            referenced_assemblies = refs,
            metadata_only = true,
            code_executed = false
        };
    }

    private static int Main(string[] args)
    {
        if (args.Length != 1)
        {
            Console.WriteLine(JsonSerializer.Serialize(new { result = "FAIL", reason = "EXPECTED_ONE_DLL_PATH" }));
            return 2;
        }
        try
        {
            if (!File.Exists(args[0]) || new FileInfo(args[0]).Length > 20 * 1024 * 1024)
                throw new InvalidDataException("MISSING_OR_OVERSIZED_DLL");
            Console.WriteLine(JsonSerializer.Serialize(Inspect(args[0])));
            return 0;
        }
        catch (Exception ex) when (ex is IOException || ex is BadImageFormatException ||
                                   ex is InvalidDataException || ex is ArgumentException)
        {
            Console.WriteLine(JsonSerializer.Serialize(new { result = "FAIL", reason = ex.GetType().Name }));
            return 2;
        }
    }
}
