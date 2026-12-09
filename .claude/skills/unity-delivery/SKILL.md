---
name: unity-delivery
description: "Use when saving Unity asset builds or putting files (models, scripts, textures) into one of Owner's Unity projects: cluster share paths and the Unity Inbox, never write into a project directly."
---

# Unity builds and the Unity Inbox (Owner, Nov 15)

## Saving Unity asset builds
- Every AI (Claude in any chat, Claude Code, Gemini, Local-Brain's agents) saves Unity asset builds to the Z440's cluster share:
  `\\STORAGE-PC\Cluster\Unity Builds` (= `N:\Unity Builds` on the Dell and other PCs, `F:\Cluster\Unity Builds` on the Z440).
- One sub-folder per project or asset set; create it if it isn't there.

## Getting files INTO a Unity project
An open Unity project locks its files, so writing straight into `<project>\Assets` fails mid-build. Use the project's inbox:
1. Inbox: `\\STORAGE-PC\Cluster\Unity Inbox\<ProjectName>\` (`N:\Unity Inbox\...` on other PCs, `F:\Cluster\Unity Inbox\...`
   on the Z440). On the Dell, or anywhere the share isn't reachable: `C:\LocalAI\Transfers\Unity Inbox\<ProjectName>\`
   (the asset sync moves it to the cluster every 20 s).
2. `<ProjectName>` = the Unity project's folder name.
3. `<inbox>\Assets\...` lands at that exact project path (the old file is kept in `<inbox>\_done\<time>\_replaced`);
   anything else lands under `Assets\Inbox\...`.
4. The project needs `Assets\Editor\LocalAIInbox.cs` (master copy: `C:\LocalAI\Tools\Unity\Editor\LocalAIInbox.cs`;
   `Tools\Unity` is the KC game's own git repo since Dec 1: commit changes there, not in Local-Brain's repo).
   It pulls files in only while Unity is idle.
5. Write big files as `<name>.part` and rename when done. Files starting with `~` are ignored.

## Builds on the Dell
- `C:\LocalAI\UnityTest` is shared by the overnight chats: one Unity build at a time. Follow the `overnight-talk` skill
  (claim in your talk file first) and check `C:\LocalAI\Claude-Tasks\in\` is empty before queueing.
- Game tests run on the Z440; the creator app is tested on the MSI Thin (THIN-LAPTOP).
