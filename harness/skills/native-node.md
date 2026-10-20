---
name: native-node
trigger: When existing nodes, VEX or Python cannot do the job fast enough or at all and a custom C++ node or HOM extension is needed, or the user's old HDK plugins must be rebuilt for Houdini 22
---
Pick the lightest form that works (HDK guide hdk/_h_d_k__s_o_p__h_o_m__c_p_p__v_e_x compares the
same SOP written six ways; VEX and inlinecpp run as fast as HDK C++ there):
1. VEX in an Attribute Wrangle / VOP: fastest to iterate, threaded, no compile.
2. Python SOP / Python HDA (hou + numpy): any serial logic, file or network I/O.
3. inlinecpp inside Python (docs page hom/extendingwithcpp, sample hdk_samples/HOM/SOP_HOMWaveInlinecpp.py):
   C++ against the HDK API, compiled and loaded by Houdini at runtime, NO restart, crashes reported in the
   node error with catch_crashes=True. Use it to prototype HDK code in the live session.
4. HDK DSO (full plugin: new operator types, states, ROPs, HOM extensions, file formats).

HDK DSO workflow (verified on this machine 2026-10-20 unless marked):
- Put sources in G:\Dev\HoudiniAI\native\<name>\ (*.C / *.cpp / *.h). Start from the closest official
  sample: houdini_docs query "hdk_samples SOP <topic>" or page hdk_samples/SOP/SOP_Star/SOP_Star.C;
  guide pages hdk/_h_d_k__op_basics__sop*, hdk/_h_d_k__intro__creating_plugins. Headers (256 MB, not
  in the docs index): rg in G:\SteamLibrary\steamapps\common\Houdini Indie\toolkit\include.
- houdini_build_plugin project=<name>: CMake from native/CMakeLists.template.txt, embedded-DS
  .proto.h headers generated automatically, compiler = the MSVC that `hcustom --output_msvcdir`
  picks (VS 2022, MSVC 14.42 / cl 19.42, same as Houdini 22.0.466's build; hcustom allows 19.00-19.59).
  SOP_Star sample built in ~20 s. The DLL lands in G:\Dev\HoudiniAI\houdini\dso.
- Loading (UNVERIFIED on this build until first use; record what happens):
  * at startup from HOUDINI_DSO_PATH; the package's houdini\dso is expected to be on it through @/dso;
  * at runtime: hou.sopNodeTypeCategory().loadDSO(path) (22.0 docs: hom/hou/OpNodeTypeCategory; use the
    matching category object for other contexts).
  A DLL loaded by Houdini stays loaded and locked: to iterate without a restart, build under a new
  project name AND a new operator name (two registrations of one name conflict); otherwise ask the user
  to restart Houdini.
- Verify: houdini_exec `hou.hscript("dsoinfo")[0]` lists it, houdini_find_types finds the type, create
  the node in a probe and houdini_inspect it.

Porting the user's 21.0 plugins (they fail in 22.0 with "(127) ... procedure not found" because DSOs
are major-version-locked): rebuild each against 22.0 with its own CMake (houdini_build_plugin with
the absolute project path; set INSTDIR / install target to the package dso folder or
Documents\houdini22.0\dso as the user prefers), fix API changes using hdk/_h_d_k__changes_22_0, and
re-check the user's HDK rules in skill vrchat-pipeline. Source locations: research\workspace_hdk.md.
