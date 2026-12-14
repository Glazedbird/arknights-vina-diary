# 第二讲 · Git 子模块的两个仓库和一个版本指针

把这页交给 ChatGPT，说「假设主项目固定工具库 A，我在本地试了 B。先让我猜同事会拿到哪个版本，再带我操作。」教学端先按[开讲说明](README.md#开讲前)选择起点。

## 谁在保存什么？

假设主项目叫 project，里面有一个名为 workflow 的工具仓库。主仓库的 .gitmodules 记录工具库的路径和来源地址。主仓库每次提交还在 workflow 这个位置记录一个确切的子仓库提交号。Git 把这个条目标为 160000，也叫 gitlink。工具库有自己的提交历史和分支。我们可以在本地换一个工具库版本，等试用通过了，再把版本号记进主项目。

以下命令都从主项目根目录运行。示例目录名 workflow 换成实际子模块路径即可。git -C workflow 相当于临时进入子仓库执行后面的命令。

## 第一次拿项目，先学会看版本

```bash
git clone --recurse-submodules <主仓库地址>
```

如果已经克隆了主项目，执行 `git submodule update --init --recursive` 即可按主项目记录的版本补齐子模块。以后切换主项目分支后，也可以用这个命令对齐版本。正在某个子模块里试用其他版本时，先看它有没有未提交的修改，以及当前试用成果是否已经保存在分支上。

| 想知道什么 | 在主仓库根目录运行 |
|---|---|
| 主仓库上一次提交固定了哪版？ | `git ls-tree HEAD workflow` |
| 子模块目录里现在实际检出哪版？ | `git -C workflow rev-parse --short HEAD` |
| 子模块内部有哪些待提交的文件？在哪个分支？ | `git -C workflow status --short --branch` |
| 本地检出的子模块版本与主仓库暂存区相符吗？ | `git submodule status -- workflow`。开头的 `+` 表示两者不同。 |

## 从试用 B 到正式采用 B

设主仓库固定 A，上游 main 已有 B。以下各行按执行顺序排列。表格中的三列是用一对临时仓库实际运行后核对的。

| 操作 | 主仓库已提交的指针 | 主仓库暂存区 | 子目录实际检出 |
|---|---|---|---|
| 开始 | A | A | A |
| `git -C workflow fetch origin`，取回上游历史 | A | A | A |
| `git -C workflow switch --detach origin/main`，试用 B | A | A | B |
| `git add -- workflow`，准备记录 B | A | B | B |
| `git commit -m "采用工具库 B" -- workflow`，记录选择 | B | B | B |

`--detach` 表示直接查看某个提交。如果还要动手修改工具库，先用 `git -C workflow switch -c trial/my-change` 建分支，把改动提交在子仓库里。要让别人复现，先让子仓库的提交在有权限访问的远端分支上可取，再发布主仓库指针。两个仓库分别推送。主仓库暂存子模块路径时，只记录子仓库当前的提交号。

## 只想试旧版的一个目录

例如想试旧版 slides/，并保留当前工具库已有的其他功能。先找历史提交，再从当前版本开试用分支，只还原需要比较的目录。以下命令假定工作区干净，分支名尚未使用。

```bash
git -C workflow log --oneline -- slides/
git -C workflow switch -c trial/old-slides
git -C workflow restore --source=<旧提交号> --staged --worktree -- slides/
git -C workflow diff --cached --stat
git -C workflow commit -m "试用旧版 slides 目录"
```

最后生成的是一个新提交，内容由当前版本的其他模块和旧版 slides/ 组成。还原之前可以先用 `git -C workflow show <旧提交号>:slides/README.md` 只读查看旧文件。试用完，用 `git -C workflow switch <试用前的分支>` 回到原工作；想回到主项目暂存区指定的版本，则在主项目中运行 `git submodule update --checkout -- workflow`。这两种返回目标可能不同。

## 理解检查

主项目已经发布，仍固定 A。你在工具库分支提交了 B，并只推送了这个工具库分支。同事这时第一次递归克隆主项目，会拿到 A 还是 B？如果主项目也要采用 B，你还需要在哪个仓库做什么？

<details><summary>核对思路</summary>

同事会拿到 A。发布工具库 B 让它可以被取到。要采用 B，先让主项目的子模块目录检出 B，再在主仓库暂存子模块路径、提交并推送。可以分别检查子仓库 HEAD 和主仓库提交树里的 gitlink 来验证。

</details>

[Git 子模块命令参考](https://git-scm.com/docs/git-submodule) · [Pro Git：Submodules](https://git-scm.com/book/en/v2/Git-Tools-Submodules)
