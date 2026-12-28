# 公开实现和论文差异处理记录 · fair_v1

使用本地下载包的提交号区分上游和接入修改。页码按所给 PDF。仅新入口使用 FAIR_HH_V1。保留旧驱动、老参数及历史结果供对照。新结果不能归因于某一次修复，更不能与旧计费结果直接拼接。

|对象与来源|公开实现和原文|主表决定与边界|
|---|---|---|
|HeavyLocker，Zenodo 74499f2|第 4、5、7、11 页与算法 1、2。goodMSketch.h 单次交换无法保证槽 0 始终最小，RAP 成功后也未复序。默认 L=0.5。mergetest.cpp 第193行按有效槽每个 64 bit 计算。|worker.cpp 单节点实现按计数非降序，向后移动到正确位置，严格大于才交换，最小并列取槽0。RAP 成功换键并递增，再恢复次序。按第 7 页取 L=0.7、深度6、单哈希。判断锁定用已处理条数乘 φL，最终查询仍用 φ。未评估合并。|
|StableSketch，4a52dcd|第 4 页算法 1。公开 StableSketch.cpp 与旧项目相同，乘积可溢出。|worker.cpp 按论文更新 V 和 S，V 归零换键并令 S=max(S−1,0)。使用 64 位分母及拒绝采样。哈希输入为零扩展到 8 字节的 ID。|
|WavingSketch，c1d8175|第 10 页算法 1 第 1、15 行。公开 Waving.h 用 min+1 和 int16 Incast。|Waving.h 新编译分支在补偿被逐项前缓存估计，写入估计+1。Incast 扩为 int32。采用 8 槽、单 Incast 和重部绝对计数导出，不宣称复现无偏点查询。|
|ElasticSketch，88eceb7|第 8 页图 7 在 56=7×8 时驱逐。公开 param.h 按严格大于。软件版对逐出项的累加和取最大值分支未完全写明。|RuntimeHeavyPart.h 新分支按图中等号驱逐，排除保护槽和未占用槽的误匹配。保留公开软件版轻部写入分支。保留原软件的常数乘法哈希。|
|SpaceSaving，Byron Knoll 6a90c3e|第 5、7 页图 1、4。第三方代码更新沿用最小计数加一，接入时已增加误差和零键映射。|保留 Process，使用估计值分类。没有使用 guaranteed 标志，不宣称输出有确定性保证。|
|CMHeap，ElasticSketch 第三方基线 88eceb7|Count-Min 第 12、13 页按动态阈值清理堆。第三方采用定长堆，原 tmin 未更新。|标注为 Count-Min + 固定容量候选堆。复用接入代码的 ans 与堆顶比较。不能套用原文动态堆保证。|
|CountHeap，同一第三方基线|Charikar 等第 6 页 §3.2。第三方额外将中位估计下限设为 1。|保留已实现的固定堆基线，明确命名 Count Sketch + 固定堆（估计下限1）。偶数深度取中间两值整数平均。|

## 接入差异

旧 Stable 和两个堆用严格大于，旧 Elastic 真值严格大于而预测含等号，另三种含等号。现在由同一个评测器过滤输出。旧脚本混用内存规则，尤其将 HeavyLocker 未用的 14 个 string 槽也计入，现按 README 所列统一逻辑字段建模。

随机选择与哈希初始化属于本次实验配置。HeavyLocker 沿用 13 字节零补齐再追加字符 0 的 BOB64 输入，种子13对应索引1005。HeavyLocker 和 Stable 用 SplitMix64 与拒绝采样，Stable 由试验种子派生每行 MurmurHash64A 的种子。Waving 取 seed、seed+4、seed+6。Elastic 轻部 BOB32 使用 seed。双堆矩阵用 seed+37i，Count 的符号哈希另加617，按 BOB 种子表取模。CM 索引仍取 211、397。哈希族独立性未做理论证明。SpaceSaving 不使用随机数。重复试验不能替代独立数据集验证。

新入口的 HeavyLocker、StableSketch 是独立更新实现。其余沿用原工程代码或编译分支。回归检查覆盖典型边界，未证明所有输入下均与论文完全等价。
