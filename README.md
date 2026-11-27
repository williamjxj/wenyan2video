# 文言文工作坊

**把一段古文，讲成一段有画面、有旁白、有音乐的短片。**

![黄帝铸鼎乘龙：从青铜铸造到乘龙升天](webui/showcase/huangdi-panorama.jpg)

选一个故事，工作坊会整理口播稿与分镜，生成场景插画，再合成旁白、字幕、配乐和视频。

## 工作坊面板

故事、生成进度和成片都在同一个面板里。可以挑一个故事单独生成，也可以让工作坊接着处理剩余故事。

![文言文工作坊故事列表](webui/showcase/workshop-list.png)

## 一段故事，几幅画面

以「黄帝铸鼎乘龙」为例：从荆山铸鼎，到黄帝乘龙，再到湖畔传说，分镜会变成一组连贯的场景图。

<table>
  <tr>
    <td width="33%"><img src="webui/showcase/scene_001.png" alt="荆山铸鼎" width="100%"><br><b>荆山铸鼎</b></td>
    <td width="33%"><img src="webui/showcase/scene_002.png" alt="黄帝乘龙" width="100%"><br><b>黄帝乘龙</b></td>
    <td width="33%"><img src="webui/showcase/scene_004.png" alt="湖畔传说" width="100%"><br><b>湖畔传说</b></td>
  </tr>
</table>

再看几则故事：

<table>
  <tr>
    <td width="33%"><img src="webui/showcase/wusong-tiger.jpg" alt="武松打虎" width="100%"><br><b>武松打虎</b></td>
    <td width="33%"><img src="webui/showcase/yanzi-in-chu.jpg" alt="晏子使楚" width="100%"><br><b>晏子使楚</b></td>
    <td width="33%"><img src="webui/showcase/xiangyu-gaixia.jpg" alt="霸王别姬" width="100%"><br><b>霸王别姬</b></td>
  </tr>
  <tr>
    <td width="33%"><img src="webui/showcase/li-su-snow-raid.jpg" alt="雪夜入蔡州" width="100%"><br><b>雪夜入蔡州</b></td>
    <td width="33%"><img src="webui/showcase/huaguoshan.jpg" alt="花果山" width="100%"><br><b>花果山</b></td>
    <td width="33%"><img src="webui/showcase/yongxue-gathering.jpg" alt="咏雪雅集" width="100%"><br><b>咏雪雅集</b></td>
  </tr>
</table>

每集会组合画风、普通话音色、解说方式与 BGM；视频带有字幕和缓慢推拉镜头。画面由本地 ComfyUI 生成，最终由 FFmpeg 合成。

## 看看成片

点击封面，在 GitHub 中打开并播放视频。

<p>
  <a href="webui/showcase/huangdi-ascending-dragon.mp4"><img src="webui/showcase/huangdi-ascending-dragon-poster.jpg" alt="点击播放：黄帝铸鼎乘龙" width="49%"></a>
  <a href="webui/showcase/caochong-weighing-elephant.mp4"><img src="webui/showcase/caochong-weighing-elephant-poster.jpg" alt="点击播放：曹冲称象" width="49%"></a>
</p>

<p><sub>黄帝铸鼎乘龙 · 76 秒　|　曹冲称象 · 68 秒</sub></p>

## 启动

先启动本地 ComfyUI，然后在项目目录运行：

```bash
node webui/server.mjs
```

打开 [http://127.0.0.1:3005](http://127.0.0.1:3005) 使用面板。要直接生成一个故事：

```bash
~/miniconda3/bin/python3 pipeline/main.py s074
```

生成新口播稿需要在项目根目录 `.env` 中配置 `DEEPSEEK_KEY`。ComfyUI 默认地址为 `127.0.0.1:8188`。
