// Copyright (c) Waseku Ultimate Builder contributors.
// Safe read-only validation of managed IL2CPP interop assemblies.
// Copied into the LOCAL MelonLoader source checkout; NOT a game plugin.
// The current upstream Il2CppInterop #266 fixes duplicate unstripping at
// generation time. This guard refuses to activate malformed output instead
// of rewriting generated files like DS-InteropFix did.
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using MelonLoader.Utils;

namespace MelonLoader.Il2CppAssemblyGenerator
{
    internal static class AssemblyIntegrityChecker
    {
        internal static bool ValidateDirectory(string directory)
        {
            if (!Directory.Exists(directory))
            {
                Core.Logger.Error("Waseku interop check: output directory missing.");
                return false;
            }

            var dlls = Directory.GetFiles(directory, "*.dll");
            if (dlls.Length == 0)
            {
                Core.Logger.Error("Waseku interop check: no generated assemblies.");
                return false;
            }

            var checkedCount = 0;
            foreach (var file in dlls)
            {
                if (!ValidateOne(file))
                    return false;
                checkedCount++;
            }
            Core.Logger.Msg($"Waseku interop check: validated {checkedCount} assemblies; no duplicate/orphan type rows.");
            return true;
        }

        private static bool ValidateOne(string file)
        {
            try
            {
                using var stream = File.OpenRead(file);
                using var pe = new PEReader(stream);
                if (!pe.HasMetadata)
                    throw new BadImageFormatException("DLL has no managed metadata");
                var reader = pe.GetMetadataReader();
                var names = new HashSet<string>(StringComparer.Ordinal);
                var count = 0;
                foreach (var handle in reader.TypeDefinitions)
                {
                    if (++count > 300000)
                        throw new BadImageFormatException("Excessive TypeDef count");
                    var item = reader.GetTypeDefinition(handle);
                    var visibility = item.Attributes & TypeAttributes.VisibilityMask;
                    var nested = visibility >= TypeAttributes.NestedPublic
                                 && visibility <= TypeAttributes.NestedFamORAssem;
                    if (nested && item.GetDeclaringType().IsNil)
                        throw new BadImageFormatException("Orphaned nested type record");
                    var fullName = GetFullName(reader, handle);
                    if (!names.Add(fullName))
                        throw new BadImageFormatException("Duplicate type: " + fullName);
                }
                return true;
            }
            catch (Exception ex) when (ex is IOException
                                     || ex is BadImageFormatException
                                     || ex is InvalidOperationException
                                     || ex is ArgumentException)
            {
                Core.Logger.Error($"Waseku interop check: {Path.GetFileName(file)}: {ex.Message}");
                return false;
            }
        }

        private static string GetFullName(MetadataReader reader, TypeDefinitionHandle current)
        {
            var segments = new List<string>();
            var seen = new HashSet<TypeDefinitionHandle>();
            for (int i = 0; i < 128; i++)
            {
                if (!seen.Add(current))
                    throw new BadImageFormatException("Cycle in NestedClass table");
                var definition = reader.GetTypeDefinition(current);
                var name = reader.GetString(definition.Name);
                var enclosing = definition.GetDeclaringType();
                if (enclosing.IsNil)
                {
                    var ns = reader.GetString(definition.Namespace);
                    segments.Add(string.IsNullOrEmpty(ns) ? name : ns + "." + name);
                    segments.Reverse();
                    return string.Join("+", segments);
                }
                segments.Add(name);
                current = enclosing;
            }
            throw new BadImageFormatException("Excessive nested type depth");
        }
    }
}
