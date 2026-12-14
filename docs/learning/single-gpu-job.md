# 第一讲 · 用一条动态读懂项目架构

把这页发给 ChatGPT，然后说「请用旧书店的例子带我读懂这套架构。讲到重启的地方，先让我猜。」

教学端先按[学习入口的开讲说明](README.md#开讲前)确定本课起点。

## 从一次点击开始

假设你在维娜手记里输入「旧书店里的银杏书签」，点了一次生成。网页很快返回了帖子编号和作业编号，此时插画还没画出来。为什么一次操作需要两个编号？帖子编号让你稍后回到同一篇内容；作业编号让程序追踪这一次生成工作。同一篇草稿后来还可以提出一次重绘，那会是另一个作业。[网页提交入口](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/web.py#L96-L104) · [创建与重绘的入库逻辑](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/store.py#L55-L95)

| 追踪这条动态 | 哪个部分负责 | 完成后留下什么 |
|---|---|---|
| 接收主题 | 网页 API 调用存储层 | SQLite 保存帖子，同时登记一个阶段为 `story` 的作业。HTTP 202 表示已接受请求。 |
| 写故事 | 后台进程 worker 从库中领取作业，调用文本模型 | 同一次数据库事务保存场景，并把原作业的阶段改为 `draw`，重新排队。 |
| 画插画 | worker 再次领取作业，按配置加载图像模型 | 插画和参数写入媒体目录，数据库记录图片位置和草稿状态。 |
| 导出卡片 | 用户发布后请求下载，网页端调用 Chromium 排版 | 渲染后的图文 PNG 可以下载，同一发布版本可以复用缓存。 |

**worker** 是在后台持续领取工作的进程。**事务**把几项数据库修改作为一个整体提交。在这个例子中，保存故事和登记「接下来该画图」同时生效，因此下一次领取工作时可以接上已经完成的阶段。[worker 的实现](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/worker.py) · [卡片导出](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/web.py)

## 为什么一张显卡能承担两种工作？

这个部署用一个 worker 串行处理作业。写故事时它加载文本模型，轮到绘图时切换到图像模型。这样网页可以继续接收请求，两类推理可以分时使用同一张卡。代价是后来的作业可能排队，模型切换也需要时间。[模型切换和作业领取](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/worker.py#L16-L55)

读项目总览图时可以沿着「网页 → SQLite → worker → 模型」追踪这一次请求，再看结果存在哪里。读工程路径图时可以换个问题：先前做过什么、当时的结果怎样影响了下一步选择？前者解释运行中的分工，后者解释项目怎样演进。

## 请先预测，再看源码

故事已经保存，作业到了绘图阶段。worker 领到它、开始画图，图片还没写完就重启了。恢复后会重新写故事、重新画图，还是直接显示完成？请指出数据库里哪两个字段可以帮你判断。

<details>
<summary>讲解时核对答案</summary>

此时作业的阶段是 <code>draw</code>，执行状态是 <code>running</code>。worker 重启时将遗留的运行中作业恢复为可领取状态，同时保留阶段。再次领取后，它会用已保存的场景重新执行绘图阶段。这种恢复保留了已经提交的故事；一张图内部的扩散采样进度没有作为检查点写入数据库。

</details>

[故事阶段的事务](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/worker.py#L65-L83) · [启动时的恢复逻辑](https://github.com/Glazedbird/arknights-vina-diary/blob/main/arkpicture/worker.py#L174-L192)

以上步骤依据链接中的公开代码版本。书店主题用于串起各模块，重启问题是根据代码推演的练习。对模型画出的书签是否清晰，需要另看实际样图。
