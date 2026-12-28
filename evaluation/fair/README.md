# 七种 Sketch 单流高频项 Benchmark · fair_v1

主表比较在预先给定的配置集合中，达到指定 Precision 和 Recall 所需的最小逻辑状态字节数。适用范围是单节点、单阈值、离线参数搜索。历史脚本与旧 CSV 仅用于回溯，不参与新表。论文依据见 [差异记录](PAPER.md)。

## 在 HH_Comparison_pre_GE 下运行

需要 Python 3.10+、g++ 13 或兼容的 GCC、x86-64 小端处理器，Elastic 的 SIMD 内核需要 AVX2 和 BMI。已在 Windows MinGW 上测试。每次选新的输出目录，脚本拒绝覆盖。

~~~powershell
python -B evaluation/fair/test_fair.py
python -B evaluation/fair/benchmark.py --mode pilot --budget 8192 --out results/pilot_next
python -B evaluation/fair/benchmark.py --mode grid --budget 65536 --step 1024 --seeds 13 37 101 --out results/grid_v1
python -B evaluation/fair/verify.py results/grid_v1
~~~

pilot 默认仅 α=0.3，每种算法一组配置，只检查评测流程。grid 默认使用原八条 Zipf 流，α 为 0.3、0.5、0.6、0.9、1.5、2.1、2.5、3.0。可用 --data 逐个列出输入文件。自定义数据目录作为 verify.py 的第二个参数。只有完整生成 manifest.json 且通过复核的目录可纳入比较。工作进程异常会终止运行，不能将失败当作算法未达标。全网格计算量大，按数据集分批时保持相同配置。

## 实验合同

- 每条记录 13 字节，仅前四字节小端 ID 有效，0 和 0xffffffff 都合法。保持原顺序，截断记录和空流报错。单流上限一亿条。C++ 进程只读键序列，不接收真值。每个配置、种子独立启动。HeavyLocker 每个 φ 重新建表，余者一表四查，不能据此推论多阈值在线成本相同。
- φ 依次为 1、2、5、10 除以 10000。用整数算 T=ceil(φN)。真实频数和估计频数均 ≥ T。候选重复时取最大估计值。真实集合非空、预测为空时三个指标为 0，无真实项则留空且不排名。P=TP/预测数，R=TP/真实数，F1=2TP/(预测数+真实数)。
- 每一档 50%、70%、95% 要求同一个配置在所有指定种子下 P 和 R 同时达标，用整数比较。该保守规则由本项目约定，不能解释成成功概率或置信区间。确定性 SpaceSaving 的多次结果不独立。主表保留并列第一，同算法同字节优先取参数字典序靠前者。NO_PASS_IN_GRID 只表示网格未找到。
- grid 默认每 1024 B 一个预算点，含预算上限。每个点按实际公式选不超预算的配置。单桶参数选最大容量。Stable 和双堆深度 1 至 8，Elastic 重部与双堆候选部分占可用空间的目标比例为 10%、25%、50%、75%、90%。堆容量向下取偶数、至少 2。pilot 深度 3、比例 50%。所有网格去重，不按真实标签或竞争对手结果删点。对内存接近的胜者宜缩小全体相同的步长复验。显示的最小值仅限所测网格，在同一条流选参及评估不能直接主张对新流的表现。

## 逻辑内存 logical_v1

ID、普通计数、逻辑引用和索引均为 4 B，保留算法要求的标记与辅助字段。按预留容量计，计入候选结构、哈希和活跃随机状态。统一排除 ABI、对齐、分配器、容器包装、外部静态配置、临时计算和结果区，以及其他任务专用数组。计费是可比较的逻辑模型，不能据此保证程序在相同物理 RAM 内运行。旧 string、64 位容器和指针在一些实现内部仍存在。

|算法|CSV 中 a,b,c 的含义|主结构 B|辅助 B|状态 B|
|---|---|---:|---:|---:|
|HeavyLocker|桶数，10L，0|48a|ceil(a/8)|16|
|StableSketch|深度，宽度，0|12ab|0|8a+8|
|WavingSketch|桶数，0，0|64a|4a|12|
|ElasticSketch|桶数，轻部字节，0|56a|4a+b|4|
|SpaceSaving|槽数，0，0|8a|24a+9(10+floor(4a/3))|8|
|CMHeap|堆容量，深度，宽度|8a+4bc|18a|4+4b+8|
|CountHeap|堆容量，深度，宽度|8a+4bc|18a|4+8b|

HeavyLocker 每桶按论文保留一位锁，实际即时计算，状态为已处理长度、哈希种子和 RNG。Stable 每行 64 位哈希种子及一个 64 位 RNG。Elastic 七个键值对加一个负票计数，轻部 8 位。Waving 辅助 Incast 为有符号 32 位。SpaceSaving 逻辑槽为键、误差及两个引用，另预留最多 a 个含计数和三个引用的组，两端引用计入状态。索引每位置 9 B，包含 ID、位置和占用标志。双堆统一按两倍堆容量的逻辑索引计，覆盖索引而非按具体 unordered_map 或 Cuckoo ABI 计费。容量变化可能影响相近名次，报告中应公开这些假设。

## 结果复核

trials.csv 按配置、种子和阈值列出三项内存、真值与预测数、TP/FP/FN、指标、达标位。候选摘要基于排序后的去重键值对，每个字段四字节小端。summary.csv 汇总达标配置，best_in_grid 标记并列最小值。manifest.json 记录版本、源文件摘要、输入和输出摘要、可执行文件摘要及网格。verify.py 重新解析原始 DAT 统计真值，核对完整性、计费函数、指标和排名。该脚本不从摘要反推每个 TP，核对候选需要重新运行并对比明细。
