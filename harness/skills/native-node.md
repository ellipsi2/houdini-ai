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
- Loading:
  * at startup from HOUDINI_DSO_PATH (defaults to HOUDINI_PATH/dso, so the package's houdini\dso and
    Documents\houdini22.0\dso are searched; the 7 ported user plugins loaded this way, 2026-10-20);
  * at runtime, no restart: hou.sopNodeTypeCategory().loadDSO(path) (docs hom/hou/OpNodeTypeCategory; use
    the matching category object for other contexts). Verified 2026-10-20: SOP_Star built, loaded from a
    scratch path, hdk_star registered and cooked (10 points) in the running session.
  A DLL loaded by Houdini stays loaded and locked: to iterate without a restart, build under a new
  project name AND a new operator name (two registrations of one name conflict); otherwise ask the user
  to restart Houdini.
- Verify: houdini_exec `hou.hscript("dsoinfo")[0]` lists it, houdini_find_types finds the type, create
  the node in a probe and houdini_inspect it.

Porting the user's 21.0 plugins. Each installed DLL embeds a 21.0.x VERSION string; they fail in 22.0
with "(127) ... procedure not found" (DSOs are major-version-locked). Sources (research\workspace_hdk.md),
all under J:\Models\@NewWorkspace:
  SOP_ShellWeightSync -> cloth_03\shell_weight_sync      Picoweight -> cloth_02\houdini_picoweight
  MochiFitterHDK (+ older SOP_MochiFitter?) -> Avatars\mochifitter
  SOP_BakeryBridge -> world-tepo\hdk_unity_bakery_interfaces\hdk
  SOP_CaptureRenamer -> cloth_02\houdini_capturerenamer  SOP_UVCopyByTopology -> hdk_uv_copy_by_topology
  SOP_VRCConstraint -> cloth_03\houdini_vrcconstraint    SOP_Gemstone, SOP_TextureTransfer -> source MISSING
Steps, per plugin:
- Ask before editing the user's project; prefer a copy under native\ if they want the original kept.
- 22.0's HoudiniConfig.cmake adds /std:c++20 to every target. Remove the projects' own C++17 pins
  (shell_weight_sync CMAKE_CXX_STANDARD 17, picoweight cxx_std_17, picopainter) so they do not fight it.
- Replace hard-coded houdini21.0 paths (picoweight copies its viewer-state .ui to
  Documents\houdini21.0\config\Applications; uv_copy last installed to %USERPROFILE%\houdini21.0\dso).
- Old CMake files pin HFS=C:/houdini, a junction to the Steam Houdini Indie folder, so it now means 22.0.
- Build with houdini_build_plugin project=<absolute path>; fix compile errors with
  hdk/_h_d_k__changes_22_0 and the headers. A DLL loaded by the running Houdini is locked: the old 21.0
  copies in Documents\houdini22.0\dso fail to load, so they are not locked, but a freshly loaded rebuild is.
- Re-check the user's HDK rules in skill vrchat-pipeline before changing their logic.
