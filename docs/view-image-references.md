# View-image references and aligned controls

The image panel freezes a camera and scene version, prepares local inputs, requests a bilingual plan review, and generates only after the user confirms that plan's SHA-256 digest. The native image runtime still makes one image-tool call and stops on failure. It does not fall back to another provider.

The reference picker supports project videos, uploaded photos and GPU keyframes, earlier generated images, and local uploads. A selection stores its project-owned source, timestamp or result index, optional normalized crop, role, subject/object, and note. Video extraction uses FFmpeg; crops do not add implicit padding. Frame buttons use the probed frame rate; variable-frame-rate stepping has not been validated. Explicit adoption metadata is required before a generated result can become an automatic consistency reference.

Automatic selection considers every visible tracked person and animal. Identity scores use mask area and sharpness, with source body facing compared to the target facing when body observations exist. Animal masks work without body estimates. Tracked prominent or held props can supply prop references. Missing identity evidence remains explicit. Background selection greedily maximizes newly covered target surfaces, with sharpness weighting and source-view depth occlusion checks. Nearby explicitly adopted generated images are optional appearance consistency inputs, never geometric observations.

The current camera captures the white render, instance IDs and logarithmic camera-Z depth on the same grid. The snapshot derives a colour-ID map, near-white/far-black depth guide, rig skeleton and optional alignment contours. Source-camera depth captures use the original scene at each source time. Source colours are projected into the target geometry; GPU frame intrinsics are used when sampling a calibrated GPU frame, and source subject masks exclude moving identities from static background projection. This is colour projected onto approximate scene geometry, not recovered unseen texture. Unobserved pixels remain transparent.

The render, source-colour projection and colour-ID map are available for registered editing. Animation keyframes include render, colour IDs, depth and skeleton by default. Target-camera editing can use the white render or source-colour projection as the edit base and include an aligned contour mask. Saved individual controls retain the target resolution and pixel alignment.

## Two input budgets

The logical input budget is ten images including enabled controls. The role order is render, colour IDs, identity, current-time expression, source colour, setting/props, depth, skeleton, style, consistency. Manual choices win ties within a role. Controls and references share this budget; low-priority enabled controls can be dropped. The plan records omitted inputs and reasons. An explicit manual identity replaces the automatic reference for that subject.

The connected native image tool was observed to accept at most **five attached files**. The transport therefore packs multiple identities into labelled identity panels and other references into labelled appearance panels. Extra layout controls can also share a layout sheet. Each panel retains its own role, original path, source, reason and SHA-256 hash. Cast links identify both the attachment number and panel letter. The panel shows the actual transport sheets before confirmation. Original logical inputs and transport files are both rechecked before generation. Packing may reduce the effective resolution of small reference details; it does not add information to low-resolution source footage.

## Layout strength

New snapshots default to `strict`. `strict` keeps the original render and contour alignment. Editing an original or selecting an edit base forces strict. `moderate` creates `render-layout.png`, with head ellipses and rounded hand blocks located from mesh or bone bounds; the remaining image is lightly blurred. `loose` sends coarse IDs, depth and skeleton as its layout controls and never sends the white render. Raw render and control files remain in the handoff for inspection. All derived guides keep the target pixel grid. Nearby occluding object pixels are protected during head/hand replacement.

Body skeletons omit facial/finger bones and can include a short head-facing segment. Mesh labels and bone conventions vary: missing head landmarks fall back to an estimated upper-subject region, recorded in the plan. Unknown hands are not fabricated. Smooth regions are guides, not observed anatomy. Large camera changes and crude geometry can still cause overlap errors.

Each visible subject can receive one expression reference from the nearest source time with a nonempty subject mask. Observed face and wrist keypoints determine the crop when available. Otherwise the upper 60% of the subject mask box is explicitly labelled an estimate; it can miss a lowered or sideways animal head. Missing expression evidence and budget omissions remain visible. These references supply expression, face and hand details, never source-camera placement.

The prompt gives camera/placement priority to the layout and detail-shape priority to identity/expression evidence. Moderate/loose requests avoid exact-silhouette language. Review and confirmation remain required for each new strength; changing a control invalidates the previous confirmation. The panel previews the exact images that will be attached.

## 中文

出图先冻结场景版本、机位和时间，再准备像素对齐的白模、色块、深度、骨架等控制图。可从原片、项目图、已有生成图和上传文件选择参考，设置用途、对应的物体、裁剪及备注。

逻辑输入预算和附件数量受限。界面会显示实际发送的图板及略去的输入。默认采用严格构图，也可以选适中或宽松。改控制图或构图档位后须重新核对方案和确认。
