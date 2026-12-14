# PLT-04｜声明式底座｜不可变基础设施与镜像工厂：Golden Image 流水线、内核升级波次与配置烘焙权衡

> **一句话**：把生产宿主机当作可 SSH 登录并反复在线打补丁的长寿服务器，会在数周内把同构集群撕裂成雪花节点，并在回滚和突发扩容时引爆级联故障；可维护的底座做法是把 OS、内核、容器运行时与监控代理前移至离线 Golden Image 镜像工厂，以分层烘焙消除启动期外部软件源依赖，再用渐进检查点波次替换与事件驱动 CVE 重建将 1,000 节点舰队的升级窗口与高危漏洞暴露收进可控边界。
>
> 🎯 **这篇文档解决什么问题**：
> - 为何 100 台初始一致的可变主机，在每周仅 2.0 次未记录手工改动的温和运维下，第 4 周全员零漂移概率就跌至 0.034%，1 年后更有 64.7 台沦为雪花服务器？
> - 为何把大包安装塞进 `user-data` 后，单节点启动 480 s 叠加外部 `apt`/`yum` 源 1% 偶发失效率，会让 200 台突发扩容首波全成率跌至 13.40%、完工拖到 16.14 min（比 75 s 全烘焙慢 9.9 倍），外部源一挂则全站扩容归零？
> - 为何开启 Amazon EBS Fast Snapshot Restore（FSR）后，200 台跨 3 AZ 突发扩容时 64 GiB 快照仅 30 台享受即时初始化、剩余 170 台（85.0%）仍回退 S3 懒加载？
> - 为何采用「月度重建镜像 + Karpenter 默认 30 天节点过期（`expireAfter: 720h`）」，看似将单节点最大年龄锁在 30 天，却让未修补高危 CVE 最坏暴露拉长至 60.00 天？
>
> 使用方式：第 1 章建立雪花漂移模型并对照 Bottlerocket/Talos 不可变 OS 护栏；第 2 章拆解 Packer/EC2 Image Builder 六阶段工厂、分层构建算术与 AMI 废弃陷阱；第 3 章量化 200 台扩容 Bake vs Boot 权衡与 EBS FSR 积分边界；第 4 章建立 1,000 节点波次升级与重建周期 CVE 暴露模型；第 5 章对照监管裁定、开源缺陷与机制推演；值班排障可直接翻到第 6 章。文中公开资料核对于 2026 年 12 月。

## 导读 · 先给结论

- **可变主机在数周内退化为雪花集群**：100 台主机、每周 2.0 次未记录手工改动下（`calc/04.py`），第 1 周全员零漂移概率 13.534%，第 4 周跌至 0.034%，第 12 周漂移 21.3 台，第 52 周升至 64.7 台（64.65%）[[1]](https://martinfowler.com/bliki/SnowflakeServer.html)[[2]](https://martinfowler.com/bliki/PhoenixServer.html)；解法是运行期只读、升级即替换的不可变 OS[[3]](https://martinfowler.com/bliki/ImmutableServer.html)[[18]](https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md)。
- **启动拉包会把 200 台扩容拖慢近 10 倍**：75 s 全烘焙（失效率 0.05%）首波全成率 90.48%，100% 期望耗时 97.9 s（1.63 min），缺口 283.6 node-min；480 s 启动拉包（外部源失效率 1.00%）首波全成率 13.40%，期望 1.886 轮、耗时 968.5 s（16.14 min），缺口 1,651.5 node-min；外部源 50% 失败时拖至 79.99 min，停服则扩容归零[[9]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/user-data.html)[[10]](https://docs.cloud-init.io/en/latest/explanation/boot.html)[[22]](https://blog.centos.org/2023/04/end-dates-are-coming-for-centos-stream-8-and-centos-linux-7/)。
- **分层工厂与卷初始化对冲全烘焙两类隐性税**：40 个服务月发 8 版时，单体 AMI 产出 480 份/月、耗时 10,560.0 min（176.00 h）；改用「3 类 OS 周度烘焙 12 份 AMI + 320 次 OCI 构建」，AMI 减 40.0 倍、总构建降至 1,064.0 min（17.73 h，降 9.92 倍）。EBS FSR 积分按 $`\min(10, 1024/S)`$ 发放，64 GiB 快照在 3 AZ 仅覆盖 30 台即时恢复、170 台（85.0%）回退懒加载，需叠加精简根卷与预置初始化速率（100–300 MiB/s）[[11]](https://docs.aws.amazon.com/ebs/latest/userguide/initalize-volume.html)[[12]](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-fast-snapshot-restore.html)[[13]](https://docs.aws.amazon.com/ebs/latest/userguide/volume-creation-credits.html)。
- **1,000 节点升级用渐进检查点优于均匀 5% 波次**：单批 5%（50 台、20 批，15 min 验证 + 4.25 min 替换）需 385.00 min（6.42 h；纯验证 300.0 min = 5.00 h）；改用 `[1%, 5%, 20%, 50%, 100%]` 渐进检查点（1% 浸泡 30 min，子批上限 10%），总窗口压至 161.00 min（2.68 h，快 2.4 倍）[[14]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/understand-instance-refresh-default-values.html)[[15]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/asg-adding-checkpoints-instance-refresh.html)。
- **月度重建若仅靠 30 天被动 TTL，高危 CVE 最坏暴露 60 天**：第 29 天新建节点再活 30 天（Karpenter 默认 `expireAfter: 720h`），使包最大年龄与最坏 CVE 暴露达 60.00 天（平均 30.00 天）；主动 AMI Drift 压回 30.27 天（平均 15.27 天），紧急 CVE 通道（2.00 h 构建 + 6.42 h 波次）压至 8.42 h（0.35 天）[[20]](https://karpenter.sh/docs/concepts/disruption/)。

本篇落在「状态与漂移」维度的收官位置，承接 `PLT-01` 至 `PLT-03` 的云资源状态治理并衔接 `PLT-05` 的交付与自依赖。镜像工厂把计算节点内部的 OS、内核与运行时同样收敛为可哈希、可回滚的不可变制品。

![镜像工厂把宿主机变更前移为构建、扫描、金丝雀与波次替换闭环](assets/04-immutable-infra-image-factory/fig-01.svg)

| 章节 | 回答的线上问题 | 核心机制 | 首选工具 |
|---|---|---|---|
| 第 1 章 | 为何在线打补丁必成雪花集群？不可变 OS 如何封死漂移？ | 泊松漂移、Phoenix/Immutable 范式、`dm-verity`、SquashFS、A/B 分区 | Bottlerocket、Talos Linux、`calc/04.py` |
| 第 2 章 | Golden Image 工厂怎么搭？如何避免业务发版拖垮构建？ | 六阶段流水线、分层解耦、HCP Packer 撤销、AMI 废弃与注销 | Packer HCL2、AWS EC2 Image Builder |
| 第 3 章 | 200 台扩容为何被 `user-data` 拖死？开了 FSR 为何仍慢？ | `cloud-init` 五阶段、几何极值重试、EBS FSR 积分桶、预置初始化速率 | `cloud-init`、EBS FSR、Provisioned Rate |
| 第 4 章 | 1,000 节点内核补丁如何排波次？月度重建 CVE 暴露多长？ | 均匀波次 vs 渐进检查点、Instance Refresh 默认值、AMI Drift vs TTL | ASG Instance Refresh、Karpenter、PDB |
| 第 5 章 | 雪花漏布、外部源退市与不可变 OS 升级缺陷如何引爆？ | 手动漏机与回滚反噬、序列化故障、跨版迁盘打满、强制过期风暴 | SEC 裁定、GitHub Issue 源码追踪 |
| 第 6 章 | 值班排查镜像滞后、扩容卡死或波次中断怎么按步骤动手？ | 12 项量化检查阈值、启动链路定位、FSR 核验与应急回滚动作 | `packer`、`aws`、`kubectl`、`apiclient` |

---

## 第 1 章 · 雪花服务器的必然演化与不可变 OS 的物理护栏

只要运维人员仍被允许 SSH 登录生产宿主机敲 `apt upgrade`、`yum install`、手改内核参数或拷贝补丁，哪怕初始模板完全一致，几周之内集群就会分裂成彼此不可互换的雪花服务器。不可变基础设施的工程价值在于彻底切断「手工救急 → 状态分叉 → 扩容与回滚失控」的恶性循环。

### 1.1 为何 SSH 在线打补丁必然演变为雪花服务器：泊松漂移模型

Martin Fowler 于 2012 年 7 月 10 日在《Snowflake Server》中指出：维持长寿服务器需要反复打 OS 补丁、升级依赖与微调配置，混杂着命令行操作、图形界面点击和手工改文件，最终每台机器都沦为独一无二的雪花——滑雪场欢迎雪花，数据中心最怕雪花[[1]](https://martinfowler.com/bliki/SnowflakeServer.html)。雪花节点导致四类直接隐患：硬件故障时难以按原配方复现替代机；集群实例行为分叉；测试环境无法镜像生产复现排障；发布或回滚动作在多数节点上正常，却在少数携带历史残留的节点上引爆事故。

配置管理工具（Ansible、Chef、Puppet）常被寄望于靠周期性配置同步把漂移拉回基线。但 Kief Morris 在 2013 年 6 月 13 日发表于 Martin Fowler Bliki 的《Immutable Server》中点破了上限：配置工具难以完整接管一台 Linux 主机的全部文件、内核模块、旧动态库残留与包管理器状态，任何落在清单之外的手工排障或半途中断升级都会沉淀为隐性漂移[[3]](https://martinfowler.com/bliki/ImmutableServer.html)。

下面用泊松模型量化温和手工干预下的漂移速度（示意参数，脚本见 `calc/04.py`）。设集群有 $`N = 100`$ 台初始一致的可变主机，全舰队每周发生 $`m = 4`$ 次手工 SSH 干预，每次波及 5 台，单次触达有 $`q = 10\%`$ 概率在纳管范围外留下至少 1 处未记录差异。全舰队每周新增漂移速率为：

$$\lambda_{\text{fleet}} = 4 \times 5 \times 0.10 = 2.0\text{ 次/周}, \qquad \lambda_{\text{host}} = \frac{\lambda_{\text{fleet}}}{N} = 0.02\text{ 次/(台·周)}$$

运行 $`W`$ 周后，单机期望未记录差异 $`\mu(W) = \lambda_{\text{host}} W`$，单机零漂移概率 $`e^{-\mu(W)}`$，期望已漂移主机数 $`N(1 - e^{-\mu(W)})`$，全舰队 100 台同时零漂移的概率为 $`e^{-\lambda_{\text{fleet}} W}`$。运行 `python3 calc/04.py` 得：

| 持续运行时间 $`W`$ | 单机期望差异 $`\mu(W)`$ | 单机已漂移概率 | 期望已漂移主机数（100 台） | 全舰队零漂移概率 |
|---|---:|---:|---:|---:|
| 第 1 周 | 0.02 | 1.98% | 2.0 台 | 13.534% |
| 第 4 周（1 个月） | 0.08 | 7.69% | 7.7 台 | 0.034% |
| 第 12 周（1 个季度） | 0.24 | 21.34% | 21.3 台 | 0.000% |
| 第 26 周（半年） | 0.52 | 40.55% | 40.5 台 | 0.000% |
| 第 52 周（1 年） | 1.04 | 64.65% | 64.7 台 | 0.000% |

![100台可变主机12周漂移21.3台，52周升至64.7台](assets/04-immutable-infra-image-factory/fig-02.svg)

前 4 周单台主机仍有 92.3% 的概率保持干净，很容易麻痹值班团队；但站在 100 台集群整体看，第 1 周末全员一致概率只剩 13.534%，第 4 周末跌到 0.034%（已漂移 7.7 台），第 52 周 64.65% 的主机（64.7 台）各自背负不同历史残留。此时执行一次手工回滚，旧代码与新标志位碰撞就会演变成第 5.1 节的惨案。

### 1.2 从 Phoenix Server 到 Immutable Server：把配置同步改为制品替换

Martin Fowler 同日（2012 年 7 月 10 日）撰写《Phoenix Server》（由 Kornelis Sietsma 命名）：即便没有硬件损坏，也周期性销毁并从自动化配方白纸重建服务器，将配置漂移的存活寿命强行截断在单次重建周期内[[2]](https://martinfowler.com/bliki/PhoenixServer.html)。《Immutable Server》进一步将这一原则推向终点：实例一旦部署接流即禁止原地修改，任何补丁、内核升级或代理更新都在离线流水线打成新镜像，通过整机替换推向生产[[3]](https://martinfowler.com/bliki/ImmutableServer.html)。

落地不可变服务器需要三项配套改造：

- **有状态数据彻底外置**：宿主机根盘只放只读镜像层与可丢弃临时缓存；日志流式外推，持久化数据落入独立数据库、对象存储或可重挂云数据卷[[3]](https://martinfowler.com/bliki/ImmutableServer.html)。
- **验证前移到实机镜像门禁**：所有节点共享同一只读镜像哈希，金丝雀区跑通的启动链路与内核 ABI 与生产第 1,000 台完全同源，避免可变环境下每台机器撞出不同包依赖冲突。
- **回滚重获确定性**：回滚只需将启动模板或节点池切回上一份编号健康的只读镜像并替换实例，彻底告别在活体主机上运行逆向卸载脚本的不可控中间态。

### 1.3 不可变节点 OS 的内核级约束：Bottlerocket 与 Talos Linux 架构对比

仅靠制度口头约束「不许 SSH」，深夜 P0 救火时仍会被突破。面向云原生容器编排的专用不可变操作系统——Bottlerocket 与 Talos Linux——选择从内核和文件系统层面物理封死运行期可变性：

- **Bottlerocket（AWS 开源容器宿主 OS）**：根据其 `SECURITY_FEATURES.md`，自 `v0.3.0` 起内置 Linux 内核 `dm-verity` 只读不可变根文件系统（通过 Merkle 哈希树对块设备做透明完整性校验，检测到篡改或损坏即触发内核快速失败）、无状态内存 `tmpfs` `/etc`、默认不装交互式 Shell/Python/包管理器、强制 Enforcing SELinux 与自动安全更新；`v1.1.0` 引入完整性模式内核锁定，`v1.15.0` 支持 Secure Boot[[18]](https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md)。配置通过声明式本地 API（`apiclient`）写入受模式约束的数据存储，OS 升级靠 A/B 双分区原子切换并在启动失败时回退，应急排障仅允许经受审计的独立控制/管理容器接入。
- **Talos Linux（Sidero Labs 开源 K8s 专用 OS）**：据其官方 `Architecture` 文档，Talos 以单一版本化、签名、不可变镜像原子分发，内部核心组件经本地套接字通过 gRPC 通信[[19]](https://docs.siderolabs.com/talos/v1.14/learn-more/architecture)；其根文件系统分三层：底层为环回挂载进内存的只读 `squashfs`，中层为每次重启重建的运行期 `tmpfs`（含 `/dev`、`/proc`、`/run`、`/sys`、`/tmp` 与内部 `/system`），持久层仅把 `/var`（`etcd`、`kubelet`、`containerd`）与 `/etc/kubernetes` 叠加层落盘至独立分区，内容跨重启与升级保留[[19]](https://docs.siderolabs.com/talos/v1.14/learn-more/architecture)。整体架构上，Talos 移除 SSH、Shell、包管理器与 `systemd`，由 Go 编写的 `machined` 替代传统 Linux init（PID 1），外部通过 `apid` 暴露的声明式 gRPC API 运维，并以 A/B 镜像方案支持升级启动失败时自动回退。

| 对比维度 | 通用 Linux + Ansible | 通用 Linux Golden Image | Bottlerocket | Talos Linux |
|---|---|---|---|---|
| 根文件系统保护 | 可写 ext4/xfs | 可写（靠流程禁 SSH） | 只读 + 内核 `dm-verity`[[18]](https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md) | 只读内存环回 `squashfs`[[19]](https://docs.siderolabs.com/talos/v1.14/learn-more/architecture) |
| Shell / SSH / 包管理器 | 完整保留 | 需自行裁剪加固 | 默认移除（可选应急容器） | 完全移除，仅 mTLS gRPC API |
| 配置入口 | 分散文本文件 | `cloud-init` / 烘焙文件 | `apiclient` + 跨版迁移 | 声明式 YAML MachineConfig |
| OS 升级模式 | `apt`/`yum` 逐包原地改 | 整机销毁替换（AMI） | A/B 分区翻转 或 AMI 替换 | 整包原子升级 + 自动回退 |
| 适用场景 | 遗留非云原生单体 | 通用 VM 与定制内核 | AWS EKS / ECS 容器舰队 | 裸金属、多云与自建 K8s |

与兄弟书稿的边界：单机 UEFI 引导、`systemd` 关键路径、`kpatch` 内核热补丁、`kdump` 与 Watchdog 详见《SRE-System》[SYS-09｜硬件与虚拟化｜启动链路与内核韧性：UEFI、systemd、kpatch 热补丁、kdump 与 Watchdog](https://zyaochen.github.io/sre-system/09-boot-kpatch-kdump/)；本篇聚焦平台层镜像工厂、烘焙策略与千节点舰队的不可变替换。

---

## 第 2 章 · Golden Image 镜像工厂全生命周期与分层烘焙架构

工业级镜像工厂的核心是让机器镜像享有与业务代码同等的 CI/CD 纪律：声明式配方入 Git、定时与漏洞事件双触发、自动化 CVE 阻断与金丝雀实机验收、跨区加密分发以及到期注销。缺乏按频率切分的分层设计，镜像工厂很快会被高频业务发版拖垮。

### 2.1 六阶段镜像工厂流水线：Packer HCL2 与 AWS EC2 Image Builder 对比

构建云平台 Golden Image 主要有两套主流引擎：

- **HashiCorp Packer + HCP Packer**：跨云开源镜像构建工具，通过单一 HCL2 配置并行产出 AWS AMI、Azure、GCP、VMware 等多平台一致镜像[[4]](https://developer.hashicorp.com/packer/docs/intro)。其 `amazon-ebs` 构建器会启动临时构建 EC2 实例、顺序执行 Provisioner 完成补丁与加固、关机对根卷打快照并注册为 EBS-backed AMI，最后清理临时资源[[5]](https://developer.hashicorp.com/packer/integrations/hashicorp/amazon/latest/components/builder/ebs)。配合 HCP Packer 元数据注册表，平台可集中追踪每个产物的创建时间、关联 Git Commit 与频道指针，并在高危漏洞披露时调度版本撤销[[6]](https://developer.hashicorp.com/hcp/docs/packer)。
- **AWS EC2 Image Builder**：全托管云原生服务，将流水线抽象为 Recipe（基础镜像 + 构建/测试 Component）、Workflow（构建与测试编排）、Infrastructure Configuration（构建实例规格、私有子网、IAM 角色与失败处理）以及 Distribution Settings（多区复制、KMS 加密与跨账号/Organizations 共享），并在流水线配置阶段原生集成定时触发与漏洞扫描[[7]](https://docs.aws.amazon.com/imagebuilder/latest/userguide/what-is-image-builder.html)。

一条生产级 Golden Image 流水线包含六个串联门禁（见导读 `fig-01`）：

1. **基线拉取**：锁定发行版官方账号 ID（Owner）与最小基础镜像，拒绝未校验的公开社区 AMI。
2. **离线烘焙**：在无公网入向端口的隔离构建子网内，经受控私有软件包镜像缓存完成 OS 补丁、内核参数固化（`/etc/sysctl.d/`）、`containerd`/`kubelet` 安装、核心系统容器镜像预拉（`pause`、CNI、CSI、日志/监控代理）与 CIS 加固，构建末清理临时凭证、SSH 主机密钥、`/etc/machine-id` 与 `/var/lib/cloud/instances`。
3. **CVE 扫描与 SBOM 归档**：生成 SBOM 并运行 Amazon Inspector / Trivy / Grype 扫描；命中未豁免 Critical/High CVE 直接中断分发（SLSA 签名与 SBOM 定界见 [SEC-16｜云原生与供应链｜软件供应链安全：依赖投毒路径、SLSA 构建等级、SBOM 漏洞定界、Sigstore 无密钥签名与部署验签](https://zyaochen.github.io/sre-security/16-supply-chain-slsa-sigstore/)）。
4. **金丝雀实机验证**：在独立校验子网拉起新 AMI 实机，验收内核版本、SELinux/只读挂载状态、`cloud-init status --wait` 退出码、`kubelet` 就绪耗时与 IMDSv2 强制策略。
5. **多区加密复制与模板绑定**：按目标生产区域各自的 KMS CMK 加密复制 AMI，经 AWS RAM 共享至生产账号，并将新 AMI ID 写入 SSM Parameter Store 或 HCP Packer 频道，生成带明确整数版本号的 Launch Template。
6. **波次替换与生命周期淘汰**：驱动 ASG Instance Refresh 或 Karpenter AMI Drift 替换存量节点；由生命周期策略定时废弃、禁用并注销过期 AMI 及快照[[8]](https://docs.aws.amazon.com/imagebuilder/latest/userguide/manage-image-lifecycles.html)。

最小可用的 Packer HCL2 模板骨架如下（注意根卷压至 40 GiB、锁定官方 Owner、开启跨区复制与启动盘加密）：

```hcl
packer {
  required_version = ">= 1.11.0"
  required_plugins {
    amazon = {
      source  = "github.com/hashicorp/amazon"
      version = ">= 1.3.0"
    }
  }
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "git_sha" {
  type = string
}

source "amazon-ebs" "golden_k8s_node" {
  region                      = var.aws_region
  instance_type               = "c7i.xlarge"
  ssh_username                = "ubuntu"
  ami_name                    = "golden-k8s-node-${formatdate("YYYYMMDD-hhmm", timestamp())}-${substr(var.git_sha, 0, 7)}"
  encrypt_boot                = true
  associate_public_ip_address = false
  ami_regions                 = ["us-east-1", "us-west-2", "eu-central-1"]

  source_ami_filter {
    filters = {
      name                = "ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"
      root-device-type    = "ebs"
      virtualization-type = "hvm"
    }
    owners      = ["099720109477"]
    most_recent = true
  }

  launch_block_device_mappings {
    device_name           = "/dev/sda1"
    volume_size           = 40
    volume_type           = "gp3"
    delete_on_termination = true
  }

  tags = {
    Name      = "golden-k8s-node"
    GitCommit = var.git_sha
    BuildDate = formatdate("YYYY-MM-DD", timestamp())
    Role      = "k8s-worker"
  }
}

build {
  sources = ["source.amazon-ebs.golden_k8s_node"]

  provisioner "shell" {
    scripts = [
      "scripts/01-os-patch-and-sysctl.sh",
      "scripts/02-install-containerd-kubelet.sh",
      "scripts/03-prepull-system-images.sh",
      "scripts/04-harden-and-clean-identity.sh"
    ]
  }
}
```

### 2.2 分层镜像工厂与构建频率算术：480 份单体 AMI 如何压低 40 倍到 12 份

把每个微服务的业务包直接烘焙进完整 OS AMI（单体 App-in-AMI），会在业务团队扩张后立刻压垮构建流水线。用 `calc/04.py` 对比两种架构（示意基线）：设平台承载 $`M = 40`$ 个业务服务、每服务月发 $`f_{\text{app}} = 8`$ 版；底层维护 $`V = 3`$ 类 OS/架构变体（x86 通用、ARM64、专用驱动），安全基线每周烘焙 1 次（每月 $`f_{\text{os}} = 4`$ 次）；单次 AMI 完整烘焙（拉机、打补丁、测试、快照、多区复制）耗时 $`22.0\text{ min}`$，单次业务 OCI 容器增量构建耗时 $`2.5\text{ min}`$。

- **单体 App-in-AMI**：每月业务发布触发 $`40 \times 8 = 320`$ 份 AMI，4 次 OS 安全重建扇出至 40 个服务再触发 $`40 \times 4 = 160`$ 份，合计每月 **480 份 AMI**、总构建耗时 $`480 \times 22.0 = 10{,}560.0\text{ min}`$（**176.00 h/月**）。
- **分层 Golden Image（OS/运行时 AMI + 业务 OCI 容器）**：底座工厂仅产出 $`3 \times 4 = 12`$ 份 Golden AMI，耗时 $`264.0\text{ min}`$（4.40 h）；业务 320 次发版走 OCI 容器耗时 $`800.0\text{ min}`$（13.33 h）；总构建耗时仅 **1,064.0 min（17.73 h/月）**。

| 指标 | 单体 App-in-AMI | 分层 Golden Image（AMI + OCI） | 改善倍数 |
|---|---:|---:|---:|
| 月均 AMI 构建数量 | 480 份/月 | 12 份/月 | 40.0× 下降 |
| 月均 AMI 构建耗时 | 10,560.0 min（176.00 h） | 264.0 min（4.40 h） | 40.0× 下降 |
| 月均业务 OCI 构建 | 0（混入 AMI） | 320 次 / 800.0 min（13.33 h） | 独立解耦 |
| 月均工厂总构建时长 | 10,560.0 min（176.00 h） | 1,064.0 min（17.73 h） | 9.92× 下降 |
| OS 安全补丁扇出半径 | 重打 40 套业务 AMI | 仅重打 3 套底座 AMI | 13.3× 收敛 |

![分层镜像工厂将月均AMI构建量从480份压低40倍至12份](assets/04-immutable-infra-image-factory/fig-03.svg)

分层切分遵循变更频率与所有权边界：L0（加固内核与只读根分区）与 L1（`containerd`、`kubelet`、观测/安全代理）按周或按月由平台 SRE 离线烘焙；L2（HCP Packer/SSM 目录与编号 Launch Template）管理多区跨账号分发；高频业务代码与动态参数（集群名、区域、短期 OIDC 凭证）留在 L3，通过 OCI 容器和 ≤16 KB 的极简启动参数注入。

### 2.3 制品目录、撤销与废弃陷阱：为何 Deprecate 拦不住存量 Launch Template

镜像退场环节存在两处高频误区：

1. **AWS AMI Deprecate 仅隐藏发现，不阻断存量启动**：AWS EC2 官方《Deprecate an Amazon EC2 AMI》明确说明，废弃后的 AMI 默认不再出现在非所有者账号的 `DescribeImages` 列表与控制台镜像目录中，但已有用户、Launch Template 与 Auto Scaling Group 只要显式持有该 AMI ID 仍可继续启动实例；真正阻止使用需执行注销（Deregister）并清理关联快照[[17]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ami-deprecate.html)。
2. **用生命周期策略叠加注册表撤销闭环退场**：AWS EC2 Image Builder 生命周期策略每日自动巡检一次，按存活天数或保留版本数跨账号跨区自动执行 Deprecate → Disable → Delete[[8]](https://docs.aws.amazon.com/imagebuilder/latest/userguide/manage-image-lifecycles.html)；IaC 消费端接入 HCP Packer 撤销状态后，引用已撤销镜像的 `plan` 会在审批前被自动拦截[[6]](https://developer.hashicorp.com/hcp/docs/packer)。注销前需先核对全账号 Launch Template 与运行中实例引用归零，避免直接注销活跃镜像引发扩容报 `InvalidAMIID.NotFound`。

---

## 第 3 章 · 烘焙（Bake）vs 启动脚本（Boot）：200 台扩容算术与 EBS 懒加载瓶颈

镜像工程里最常见的分歧集中在「提前烘焙（Bake）」与「启动脚本安装（Boot/Init）」的切分线。直接拿云厂商裸 OS 镜像，在 `user-data` 里执行 `apt`/`yum` 装大包、拉监控代理与运行时，在 1–2 台测试机上显得省事；到了 200 台突发扩容窗口，外部软件源的偶发抖动与长达 8–10 分钟的拉包延迟会叠加放大为灾难级算力缺口。

### 3.1 `cloud-init` 五阶段链路与 16 KB `user-data` 的隐形爆炸面

AWS EC2 官方文档规定，实例 `user-data` 在未 base64 编码前的原始硬上限为 16 KB（编码后长度 $`\lceil n/3 \rceil \times 4`$），且 `user-data` 属于实例属性、不会随制作 AMI 写入镜像[[9]](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/user-data.html)。许多团队为了绕过 16 KB 限制，在 `user-data` 里写一段引导脚本，启动后从对象存储或公网拉取大脚本再执行包安装。

主机内的 `cloud-init` 会按固定顺序走完五个启动阶段（官方《Boot stages》文档）：Detect（`ds-identify` 探测云平台）、Local（联网前识别数据源并应用网络配置）、Network（网卡就绪后处理 `user-data` 并执行 `disk_setup`/`mounts` 磁盘分区与挂载，随后开放 SSH/登录）、Config（执行 `cloud_config_modules` 系统配置模块，含 `runcmd`）以及 Final（执行 `cloud_final_modules`，包含软件包安装、配置管理插件与用户 `user-data` 脚本）[[10]](https://docs.cloud-init.io/en/latest/explanation/boot.html)。一旦把软件安装塞进 Config/Final，实时扩容就被三条脆弱链条绑死：

- **公网包镜像站成为全站扩容单点**：`archive.ubuntu.com`、`security.ubuntu.com` 或发行版镜像列表不受自身业务 SLO 约束，抖动即拖慢扩容，停服即阻断扩容。
- **跨时间批次隐式漂移**：未锁死小版本的 `apt-get install` 会让今天扩出的节点与昨天扩出的节点运行不同依赖补丁，自动扩缩容组反手造出雪花舰队。
- **并发冲击限流与静默退化**：200 台新实例同时通过 NAT 网关冲击外部源极易触发 HTTP 429/503 或连接重置；若脚本未严格中断退出，缺代理或缺内核调优的半成品节点会直接混入线上流量。

### 3.2 200 台突发扩容的几何极值算术：75 秒全烘焙 vs 480 秒启动拉包

用 `calc/04.py` 精确对比 200 台突发扩容下三种烘焙策略的完工时间、首波全成率与容量缺口。设目标扩容 $`N = 200`$ 台，API 发射速率 $`20\text{ 台/s}`$（$`T_{\text{api}} = 10\text{ s}`$），单次失败探测与替换开销 $`t_{\text{detect}} = 60\text{ s}`$：

- **全烘焙（Full Bake）**：OS、运行时与代理全内置，零外部包源，单机启动 $`75\text{ s}`$，云底层瞬态失效率 $`p = 0.05\%`$。
- **混合烘焙（Hybrid Bake）**：OS 与运行时已烘焙，启动期仅从同区高可用私有端点拉轻量配置，单机启动 $`135\text{ s}`$，$`p = 0.20\%`$。
- **启动期拉包（Boot-time Pull）**：裸镜像启动后在 `user-data` 中拉取外部 `apt`/`yum` 依赖，单机启动 $`480\text{ s}`$（8 min），外部源单节点失效率 $`p = 1.00\%`$。

首波 200 台全部成功的概率为 $`P(\text{Wave 1 全成}) = (1 - p)^N`$。每台失败节点并发重试，所需轮次 $`G_i \sim \text{Geom}(1 - p)`$，200 台全部就绪的总轮次 $`R = \max_{1 \le i \le N} G_i`$ 的精确期望为：

$$\mathbb{E}[R] = \sum_{k=0}^{\infty} \left(1 - (1 - p^k)^N\right)$$

首波耗时 $`T_{w1} = T_{\text{api}} + t_{\text{boot}}`$，每增加一轮重试耗时 $`T_{\text{retry}} = t_{\text{detect}} + t_{\text{boot}}`$，100% 就绪期望墙钟时间为 $`\mathbb{E}[T_{100}] = T_{w1} + (\mathbb{E}[R] - 1) T_{\text{retry}}`$，扩容期总算力缺口（node-minutes）为：

$$\text{Shortfall} = \frac{N}{60} \left(T_{w1} + \frac{p}{1 - p} T_{\text{retry}}\right)$$

| 策略 | 单机启动 | 单机失效率 $`p`$ | 首波 200 台全成率 | 首波期望失败 | ≤2 轮全成率 | 期望轮次 $`\mathbb{E}[R]`$ | 首波耗时 $`T_{w1}`$ | 100% 期望耗时 $`\mathbb{E}[T_{100}]`$ | 容量缺口 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 全烘焙（Full Bake） | 75 s | 0.05% | 90.48% | 0.10 台 | 100.00% | 1.095 轮 | 85 s（1.42 min） | 97.9 s（1.63 min） | 283.6 node-min |
| 混合烘焙（Hybrid Bake） | 135 s | 0.20% | 67.01% | 0.40 台 | 99.92% | 1.331 轮 | 145 s（2.42 min） | 209.5 s（3.49 min） | 484.6 node-min |
| 启动期拉包（Boot Pull） | 480 s | 1.00% | 13.40% | 2.00 台 | 98.02% | 1.886 轮 | 490 s（8.17 min） | 968.5 s（16.14 min） | 1,651.5 node-min |

![全烘焙75秒启动90.48%首波成功，启动拉包拖至16.14分钟](assets/04-immutable-infra-image-factory/fig-04.svg)

单机仅 1% 的失败率在 200 台齐扩时会被指数放大：首波全成率跌至 $`0.99^{200} = 13.40\%`$，86.60% 的扩容被迫进入第 2 轮及以上重试；每多一轮就要再付 540 s（9 分钟）的探测与拉包成本，最终 100% 完工耗时高达 16.14 min（968.5 s），比全烘焙的 1.63 min（97.9 s）慢了 9.9 倍，容量缺口扩大 5.8 倍至 1,651.5 node-min。

### 3.3 外部软件源抖动敏感性：从 1% 偶发失败到全站扩容归零

外部源失效率在公网抖动、镜像同步积压或发行版退市时会剧烈恶化。例如 CentOS Project 在 2023 年 4 月官方博客明确预告 CentOS Linux 7 于 2024 年 6 月 30 日终止生命周期、此后不再发布更新并归档至 `vault.centos.org`[[22]](https://blog.centos.org/2023/04/end-dates-are-coming-for-centos-stream-8-and-centos-linux-7/)。运行 `calc/04.py` 扫描启动拉包（480 s）在不同失效率 $`p`$ 下的 200 台完工耗时：

| 外部源失效率 $`p`$ | 首波就绪 | 首波失败 | 首波全成率 | 期望轮次 $`\mathbb{E}[R]`$ | 200 台 100% 期望耗时 |
|---:|---:|---:|---:|---:|---:|
| 0.10% | 199.8 / 200 | 0.2 台 | 81.86% | 1.182 轮 | 9.80 min |
| 0.50% | 199.0 / 200 | 1.0 台 | 36.70% | 1.638 轮 | 13.91 min |
| 1.00% | 198.0 / 200 | 2.0 台 | 13.40% | 1.886 轮 | 16.14 min |
| 2.00% | 196.0 / 200 | 4.0 台 | 1.76% | 2.061 轮 | 17.72 min |
| 5.00% | 190.0 / 200 | 10.0 台 | 0.00% | 2.420 轮 | 20.95 min |
| 10.00% | 180.0 / 200 | 20.0 台 | 0.00% | 3.069 轮 | 26.79 min |
| 25.00% | 150.0 / 200 | 50.0 台 | 0.00% | 4.741 轮 | 41.84 min |
| 50.00% | 100.0 / 200 | 100.0 台 | 0.00% | 8.980 轮 | 79.99 min |
| 100.00%（源全挂） | 0.0 / 200 | 200.0 台 | 0.00% | $`\infty`$ | 扩容完全阻断（$`\infty`$） |

![外部源失效率升至50%时200台扩容拖至79.99分钟](assets/04-immutable-infra-image-factory/fig-05.svg)

失效率爬升到 10% 时，200 台扩容拖至 26.79 min；升至 50% 需 8.980 轮、耗时 79.99 min；达到 100% 时整条扩容链路停摆。外部包源只留给离线镜像工厂构建期（前置私有包代理缓存），不落入生产实时扩容路径。

### 3.4 全烘焙后的隐蔽冷启动税：EBS 快照懒加载、FSR 积分上限与预置初始化速率

完成全烘焙后，200 台新实例虽在 75 s 内就绪，仍可能在接流头 3–5 分钟遭遇磁盘读延迟尖刺与容器解压卡顿。根源在于 EBS 快照的懒加载机制：建卷时存储块尚未全量落盘，首次读取每个块时才按需从 Amazon S3 拉取，带来显著首访 I/O 延迟[[11]](https://docs.aws.amazon.com/ebs/latest/userguide/initalize-volume.html)[[12]](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-fast-snapshot-restore.html)。

AWS 提供两项互补的官方预热手段，各自存在明确配额边界：

1. **Amazon EBS Fast Snapshot Restore（FSR）与卷创建积分桶**：开启 FSR 后新卷创建即全量初始化，可立即交付高达 64,000 IOPS 与 1,000 MiB/s 吞吐（支持最大 16 TiB 快照，但单区域最多同时对 5 个快照开启，且跨区复制的快照不会自动继承 FSR）[[12]](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-fast-snapshot-restore.html)。更重要的是，AWS 官方《Fast Snapshot Restore Volume Creation Credits》规定了每个「快照 × 可用区」对的积分桶上限（基于源卷完整容量 $`S_{\text{GiB}}`$ 而非已用数据量）；建 1 个卷消耗 1 积分，积分低于 1 时新卷会静默回退为普通懒加载卷[[13]](https://docs.aws.amazon.com/ebs/latest/userguide/volume-creation-credits.html)：

$$\text{FillRate (credits/h)} = \min\!\left(10,\ \frac{1024}{S_{\text{GiB}}}\right), \qquad \text{BucketSize (credits)} = \max\!\left(1,\ \min\!\left(10,\ \frac{1024}{S_{\text{GiB}}}\right)\right)$$

2. **Amazon EBS Provisioned Rate for Volume Initialization（预置卷初始化速率）**：建卷时可指定 100 至 300 MiB/s 的预置初始化速率，后台按固定带宽将快照块从 S3 刷入新卷，不受单 AZ 10 个 FSR 积分上限束缚[[11]](https://docs.aws.amazon.com/ebs/latest/userguide/initalize-volume.html)。

运行 `python3 calc/04.py` 测算 200 台跨 3 AZ（每 AZ 约 67 台）齐扩时的积分覆盖率与 300 MiB/s 全盘初始化耗时：

| 根快照容量 $`S_{\text{GiB}}`$ | FSR 补充速率（单 AZ） | FSR 桶上限（单 AZ） | 3 AZ 即时 FSR 卷数 | 回退懒加载卷数（占比） | 300 MiB/s 预置初始化耗时 |
|---:|---:|---:|---:|---:|---:|
| 32 GiB | 10.00 /h（0.1667 /min） | 10.0 积分 | 30 / 200 台 | 170 台（85.0%） | 109.2 s（1.82 min） |
| 64 GiB | 10.00 /h（0.1667 /min） | 10.0 积分 | 30 / 200 台 | 170 台（85.0%） | 218.5 s（3.64 min） |
| 128 GiB | 8.00 /h（0.1333 /min） | 8.0 积分 | 24 / 200 台 | 176 台（88.0%） | 436.9 s（7.28 min） |
| 256 GiB | 4.00 /h（0.0667 /min） | 4.0 积分 | 12 / 200 台 | 188 台（94.0%） | 873.8 s（14.56 min） |
| 512 GiB | 2.00 /h（0.0333 /min） | 2.0 积分 | 6 / 200 台 | 194 台（97.0%） | 1,747.6 s（29.13 min） |

![EBS FSR三可用区仅覆盖6至30台即时恢复，其余回退懒加载](assets/04-immutable-infra-image-factory/fig-06.svg)

数据清晰指向三条对策：将 Golden Image 根盘严格瘦身至 32–64 GiB（大缓存与日志放独立卷或实例存储）；把 FSR 定位为前 6–30 台突发先锋的缓冲垫，大批量齐扩靠 300 MiB/s 预置卷初始化速率或 Warm Pools 托底；镜像工厂发布新 AMI 时严格轮转单区 5 个 FSR 快照配额，切换完毕后及时关闭旧快照 FSR。

---

## 第 4 章 · 1,000 节点 OS/内核滚动升级波次预算与重建周期 CVE 暴露算术

离线工厂产出健康镜像后，舰队编排面临双重约束：单次内核安全补丁的滚动窗口要短到能在维护期完成，又要慢到让早期金丝雀暴露回归缺陷、且不击穿云配额与 Pod Disruption Budget（PDB）。

### 4.1 固定波次 vs 渐进检查点：1,000 节点升级窗口与并行度边界

设生产舰队规模 $`N_{\text{fleet}} = 1{,}000`$ 台（`calc/04.py`）。单批次内采用 Surge 替换：新节点启动 $`75\text{ s}`$，旧节点 `cordon` 加优雅排空 $`180\text{ s}`$，单批物理替换耗时 $`t_{\text{replace}} = (75 + 180)/60 = 4.25\text{ min}`$；每批替换后执行 $`15.0\text{ min}`$ 指标验证，单批完整周期 $`t_{\text{batch}} = 19.25\text{ min}`$。

| 固定批次比例 | 单批节点数 | 总批次数 | 纯验证耗时下限 | 含替换总窗口（min / h） | 终结优先最低健康度 | Surge 额外配额 |
|---:|---:|---:|---:|---:|---:|---:|
| 1% | 10 台 | 100 批 | 1,500.0 min（25.00 h） | 1,925.00 min（32.08 h） | 99% | +10 台 |
| 2% | 20 台 | 50 批 | 750.0 min（12.50 h） | 962.50 min（16.04 h） | 98% | +20 台 |
| 5%（常见基线） | 50 台 | 20 批 | 300.0 min（5.00 h） | 385.00 min（6.42 h） | 95% | +50 台 |
| 10% | 100 台 | 10 批 | 150.0 min（2.50 h） | 192.50 min（3.21 h） | 90% | +100 台 |
| 20% | 200 台 | 5 批 | 75.0 min（1.25 h） | 96.25 min（1.60 h） | 80% | +200 台 |

均匀 5% 波次（50 台/批、20 批、每批验证 15 min）的纯验证下限是 300.0 min（5.00 h），含替换总窗口为 385.00 min（6.42 h）。其结构性低效在于：首波直接暴露 50 台且只看 15 min，尾部第 15–20 批在镜像已跑稳数小时后却仍机械暂停。改用 `[1%, 5%, 20%, 50%, 100%]` 渐进检查点（前两波浸泡延长至 30 min，后三波在严守单子批并行上限 10% = 100 台的前提下分批推进）：

| 渐进波次 | 本波新增节点 | 10% 子批数 | 浸泡验证 | 本波耗时 | 累计耗时（min / h） | 累计进度 |
|---|---:|---:|---:|---:|---:|---:|
| Wave 1（Canary 1%） | 10 台 | 1 批 | 30.0 min | 34.25 min | 34.25 min（0.57 h） | 1% |
| Wave 2（Early 5%） | 40 台 | 1 批 | 30.0 min | 34.25 min | 68.50 min（1.14 h） | 5% |
| Wave 3（Zone-A 20%） | 150 台 | 2 批 | 20.0 min | 28.50 min | 97.00 min（1.62 h） | 20% |
| Wave 4（Half 50%） | 300 台 | 3 批 | 15.0 min | 27.75 min | 124.75 min（2.08 h） | 50% |
| Wave 5（Full 100%） | 500 台 | 5 批 | 15.0 min | 36.25 min | 161.00 min（2.68 h） | 100% |

![1000节点升级改用渐进检查点可将6.42小时窗口压缩至2.68小时](assets/04-immutable-infra-image-factory/fig-07.svg)

渐进检查点将首波爆炸半径从 50 台缩至 10 台、早期累计浸泡拉长至 60 min，同时把全舰队总耗时由 6.42 h（385.00 min）压缩至 2.68 h（161.00 min），提速 2.4 倍。并行度上限同时受三道边界制约：集群容量余量与云端 Surge 配额（详见 `PLT-15`）、有状态应用 PDB `disruptionsAllowed`（详见 `PLT-10`），以及早期波次的金丝雀统计判停灵敏度（详见 [CTL-15｜变更控制｜金丝雀的统计判定：样本量与功效、SPRT 与 mSPRT 序贯检验、多重比较与偷看问题](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/)）。

### 4.2 AWS Auto Scaling Instance Refresh 与回滚的三个真实默认值陷阱

使用 AWS EC2 Auto Scaling Instance Refresh 编排滚动波次时，官方文档披露了三项极易踩坑的默认行为：

1. **默认关闭自动回滚且采用减容替换**：根据《Understand the default values for an instance refresh》，`AutoRollback` 默认为 Disabled（`false`），`CloudWatch alarm` 与 `Checkpoints` 默认关闭，`Bake time` 默认为 0，`MinHealthyPercentage` 默认 90%、`MaxHealthyPercentage` 默认 100%（即默认先缩 10% 再补新机，而非零减容 Surge）；且 `ScaleInProtectedInstances` 与 `StandbyInstances` 在 CLI 下默认 `Wait`（死等 1 小时后失败），控制台下却默认 `Ignore`[[14]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/understand-instance-refresh-default-values.html)。
2. **检查点默认每站暂停 1 小时（3,600 s）**：启用 `CheckpointPercentages` 后若未显式设置 `CheckpointDelay`，系统在每个检查点都会默认等待 3,600 s[[14]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/understand-instance-refresh-default-values.html)[[15]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/asg-adding-checkpoints-instance-refresh.html)。
3. **绑定 `$Latest` 或 `$Default` 会直接废掉自动回滚**：《Undo changes with a manual or auto rollback》明确指出，Instance Refresh 仅在运行期间支持回滚（结束后不可回滚），且仅当 ASG 指向具体整数编号的 Launch Template 版本并在刷新时传入 `DesiredConfiguration` 时回滚才可用；配置为 `$Latest` 或 `$Default` 时回滚选项完全失效[[16]](https://docs.aws.amazon.com/autoscaling/ec2/userguide/instance-refresh-rollback.html)。

具备生产护栏的 CLI 调用模板如下：

```bash
aws autoscaling start-instance-refresh \
  --auto-scaling-group-name prod-k8s-workers-us-east-1 \
  --strategy Rolling \
  --desired-configuration '{
    "LaunchTemplate": {
      "LaunchTemplateName": "prod-k8s-worker-lt",
      "Version": "42"
    }
  }' \
  --preferences '{
    "MinHealthyPercentage": 100,
    "MaxHealthyPercentage": 110,
    "InstanceWarmup": 120,
    "SkipMatching": true,
    "CheckpointPercentages": [1, 5, 20, 50, 100],
    "CheckpointDelay": 1200,
    "AutoRollback": true,
    "AlarmSpecification": {
      "Alarms": ["prod-k8s-node-notready-high", "prod-api-5xx-canary-spike"]
    },
    "ScaleInProtectedInstances": "Ignore"
  }'
```

### 4.3 月度重建周期、节点最大存活年龄与高危 CVE 暴露窗口

「每月重建一次镜像 + 节点 30 天过期」并不等于「高危 CVE 最多暴露 30 天」。关键在于区分单台节点的开机存活年龄（Node Uptime Age）与节点所运行镜像的软件包年龄（Baked Package Age）。

设镜像定时构建周期为 $`T_{\text{build}}`$，节点被动过期 TTL 为 $`T_{\text{ttl}}`$（Karpenter `expireAfter` 默认 `720h` = 30 天[[20]](https://karpenter.sh/docs/concepts/disruption/)），全舰队 5% 波次滚动耗时 $`T_{\text{roll}} = 6.42\text{ h} \approx 0.27\text{ 天}`$：

- **机制 A（仅靠被动 TTL，无构建后主动 AMI Drift）**：第 29.9 天启动的新节点携带着 29.9 天旧的镜像，随后再活满 30 天才到期；单节点最大存活年龄虽为 $`T_{\text{ttl}} = 30.00\text{ 天}`$，但内核与包最大年龄及最坏 CVE 暴露达到 $`T_{\text{build}} + T_{\text{ttl}} = 60.00\text{ 天}`$，平均暴露 $`30.00\text{ 天}`$。
- **机制 B（定时构建后触发主动 AMI Drift 波次推进）**：新镜像过门禁后立刻更新 `EC2NodeClass` / Launch Template 并经波次替换存量节点，单节点最大年龄、包最大年龄与最坏常规 CVE 暴露同步收敛至 $`T_{\text{build}} + T_{\text{roll}} = 30.27\text{ 天}`$（平均 15.27 天）。
- **机制 C（事件驱动高危 CVE 紧急通道）**：面对 CVSS ≥ 9.0 或已被野外利用的漏洞，安全通告 Webhook 立即触发离线烘焙、扫描与金丝雀验收（2.00 h），随后进入 1,000 节点 5% 波次（6.42 h；渐进检查点仅 2.68 h），全舰队暴露压缩至 8.42 h（0.35 天）。

| 重建与退服策略 | 镜像周期 | 单节点最大年龄 | 内核/包最大年龄 | 最坏 CVE 暴露 | 平均 CVE 暴露 |
|---|---:|---:|---:|---:|---:|
| 月度构建 + 30 天被动 TTL（无 Drift） | 30 天 | 30.00 天 | 60.00 天 | 60.00 天 | 30.00 天 |
| 月度构建 + 主动 AMI Drift（5% 波次） | 30 天 | 30.27 天 | 30.27 天 | 30.27 天 | 15.27 天 |
| 双周构建 + 14 天被动 TTL（无 Drift） | 14 天 | 14.00 天 | 28.00 天 | 28.00 天 | 14.00 天 |
| 双周构建 + 主动 AMI Drift（5% 波次） | 14 天 | 14.27 天 | 14.27 天 | 14.27 天 | 7.27 天 |
| 周度构建 + 主动 AMI Drift（5% 波次） | 7 天 | 7.27 天 | 7.27 天 | 7.27 天 | 3.77 天 |
| 日度构建 + 主动 AMI Drift（高敏集群） | 1 天 | 1.27 天 | 1.27 天 | 1.27 天 | 0.77 天 |
| 事件驱动紧急 CVE 通道（2.00 h + 6.42 h） | 按需触发 | 0.35 天 | 0.35 天 | 8.42 小时（0.35 天） | 8.42 小时 |

![月度重建若仅靠30天被动TTL，高危CVE最坏暴露达60天](assets/04-immutable-infra-image-factory/fig-08.svg)

通用生产集群采用「周度或双周例行构建 + 主动 AMI Drift 推进 + 高危 CVE 事件驱动 8.42 小时通道」，即可把常规暴露控在 7.27–14.27 天、紧急 0-day 控在单工作日内，同时避免日度全舰队换血的过度抖动。

### 4.4 定期重建的调度冲突：Karpenter `expireAfter` 强制驱逐与 PDB/配额协同

在 Kubernetes 集群中使用 Karpenter 落地节点定期回收，需留意其 v1 官方《Disruption》文档明确写明的强制语义[[20]](https://karpenter.sh/docs/concepts/disruption/)：

- **`expireAfter` 属于强制驱逐，绕过 `NodePool` 预算**：节点存活超过 `spec.expireAfter`（默认 `720h` 即 30 天）即刻开始排空；`spec.disruption.budgets`（默认 10%）仅限速 Drift、Consolidation、Emptiness 等自愿驱逐，不阻挡已到期节点的强制回收。
- **`do-not-disrupt` 与 PDB 死锁警告**：官方文档警示，配置不当的 PDB 或 `karpenter.sh/do-not-disrupt` 注解可能无限期卡住过期节点排空，因此在设置 `expireAfter` 时应配套声明 `terminationGracePeriod` 作为最终排空超时上限[[20]](https://karpenter.sh/docs/concepts/disruption/)。
- **双轨解耦防同步过期潮**：若大促 1 小时内扩出 200 台节点，30 天后同一小时这 200 台会同步过期。稳妥设计是让受维护窗口预算精细限速的 AMI Drift 承担日常周度/双周换血，而把 `expireAfter: 720h` 叠配 `terminationGracePeriod: 24h` 仅作防遗漏天花板。

---

## 第 5 章 · 典型故障与公开事故：雪花漏布、外部源退市与不可变 OS 升级缺陷

以下结合监管行政裁定、开源社区缺陷调查、发行版退市通告及一组机制推演，还原雪花服务器、外部软件源依赖与不可变 OS 升级链上的真实故障形态。

### 5.1 【公开事故·媒体报道】Knight Capital SMARS 手动漏布第 8 台服务器（2012 年 8 月，SEC 行政裁定 File No. 3-15570）

美国证券交易委员会（SEC）于 2013 年 10 月 16 日发布的行政裁定文件（Release No. 34-70694，File No. 3-15570）完整记载了因手工逐机发布造出雪花节点、叠加应急卸载回滚放大故障的经典案例；SEC 认定 Knight 违反《证券交易法》Rule 15c3-5 及 Regulation SHO 相关条款，Knight Capital Americas LLC 最终以 1,200 万美元民事罚款达成和解（未承认亦未否认裁定事实）[[21]](https://www.sec.gov/files/litigation/admin/2013/34-70694.pdf)。

依据 SEC 裁定第 III 节事实认定（第 12–27 段）核实的完整链路如下[[21]](https://www.sec.gov/files/litigation/admin/2013/34-70694.pdf)：

- **僵尸缺陷代码长期滞留于可变主机**：自动订单路由系统 SMARS 运行在 8 台生产服务器上。Knight 早在 2003 年即停用名为「Power Peg」的旧功能，却从未将其从服务器清除；2005 年团队将累计成交股数计数逻辑前移，未对停用的 Power Peg 做回归验证，使其失去按目标股数停单的刹车。
- **7 月 27 日手动分批拷贝漏掉第 8 台**：为配合 NYSE 2012 年 8 月 1 日上线新零售流动性项目（RLP），新代码复用了原先激活 Power Peg 的内部标志位，原计划部署新代码时顺带移除旧代码。自 7 月 27 日起，技术人员手工向 SMARS 拷贝新代码却遗漏了 8 台中的第 8 台；团队既无书面部署规程，也无第二人复核或自动一致性校验。
- **8 月 1 日 97 封盘前报错沉没与开盘失控**：美东时间 08:01 起，处理盘前 RLP 订单时内部系统连续发出 97 封「BNET rejects」邮件，明确指出 SMARS 与「Power Peg disabled」错误；因未接入告警，09:30 开盘前无人查看。开盘后 7 台新机正常处理订单，落到第 8 台的订单则触发失效的 Power Peg 陷入高速无限拆单。
- **手工卸载回滚把 1/8 故障放大为 8/8 全舰队故障**：裁定第 27 段记录，技术团队在实盘排查时试图通过将新 RLP 代码从已正确更新的 7 台服务器上卸载来止损，反而令残留的 Power Peg 在全部 8 台服务器上被同时激活。

![手动漏布第8台与回滚误触僵尸码在45分钟致损4.6亿美元](assets/04-immutable-infra-image-factory/fig-09.svg)

约 45 分钟内，围绕 212 笔客户小额母单，SMARS 发出数百万笔子单，在 154 只股票上达成超过 400 万笔成交、超过 3.97 亿股（75 只股票成交占比超 20% 且股价波动超 5%，37 只成交占比超 50% 且波动超 10%），形成 80 只股票约 35 亿美元净多头与 74 只股票约 31.5 亿美元净空头，最终实现亏损超过 4.6 亿美元[[21]](https://www.sec.gov/files/litigation/admin/2013/34-70694.pdf)。不可变镜像工厂从洁净源码构建整机、以单一镜像哈希统一全部节点、以整机替换旧编号镜像完成回滚，可在三个节点同时掐断此类灾难。

### 5.2 【公开事件·审计报告】Bottlerocket 1.21.0 启动序列化缺陷（#4135）、跨版本迁盘打满（#2589）与 Brupop/MNG 范式冲突（#705）

不可变 OS 同样存在特有的升级失稳模式。以下三份经 GitHub API 核实的一手 Bottlerocket 缺陷记录覆盖了未锁版本、长寿节点跨代升级与双范式混用三类陷阱：

- **Bottlerocket `1.21.0` 配置序列化回归致新节点启动失败（`bottlerocket-os/bottlerocket#4135`，2024 年 8 月，已关闭修复）**：2024 年 8 月 9 日，社区报告追踪最新镜像的节点升级至 `1.21.0` 后启动失败，`early-boot-config` 向本地 API 执行 `PATCH /settings?tx=bottlerocket-launch` 返回 `Status 500: Error serializing Settings: 'unit' not allowed by Serializer`，同版本 `pluto` 解析 `settings.network.no-proxy` 也出现反序列化类型不匹配[[23]](https://github.com/bottlerocket-os/bottlerocket/issues/4135)。维护者定位为 `CredentialProvider` 可选字段缺 `skip_serializing_if = "Option::is_none"`（`bottlerocket-settings-sdk#51` 于 2024-08-09 合并），并于 2024 年 8 月 26 日发布 `v1.21.1` 修复、8 月 28 日验证关闭[[23]](https://github.com/bottlerocket-os/bottlerocket/issues/4135)。教训：即便采用不可变 OS，Launch Template 直接追踪上游 `latest` 而不经过自有金丝雀实机启动门禁，依然会被小版本回归阻断扩容。
- **跨过多代原地更新打满配置分区（`bottlerocket-os/bottlerocket#2589`，2022 年 11–12 月，已关闭修复）**：用户将旧版 Bottlerocket（`1.0.5`/`1.0.6` 或 EKS `1.7.2`）直接跨代原地更新至 `1.10.1`/`1.11.0` 时，即便根盘扩至 50 GB 仍报磁盘耗尽、节点失联[[24]](https://github.com/bottlerocket-os/bottlerocket/issues/2589)。维护者确认跨版迁移器（`migrator`）在容量受限的 `/var/lib/bottlerocket` 分区持续堆积历史数据存储副本，修复合入 `v1.12.0`（且完成跃迁后无法降级回旧版）；2025 年 8 月仍有用户反馈从 `1.32` 持续原地更新至 `1.44` 后，35 MB 的 `/var/lib/bottlerocket` 分区已用至 85%[[24]](https://github.com/bottlerocket-os/bottlerocket/issues/2589)。教训：A/B 原地更新无法替代周期性整机 Phoenix 重建。
- **EKS Managed Node Group 与 Brupop 混用引发范式撕裂（`bottlerocket-os/bottlerocket-update-operator#705`，2024 年 12 月提交，截至 2026 年 12 月仍 `open`）**：在 MNG 上叠加部署 Brupop 后，存量节点就地升至新版，但 MNG 绑定的旧 AMI 导致每次突发扩容拉起的新节点回退旧版，而更新 MNG AMI 又触发全量重启[[25]](https://github.com/bottlerocket-os/bottlerocket-update-operator/issues/705)。维护者 `KCSesh` 于 2024-12-20 明确表态：MNG 面向节点替换，Brupop 面向原地更新，两种范式冲突，官方不建议混用[[25]](https://github.com/bottlerocket-os/bottlerocket-update-operator/issues/705)。

### 5.3 【公开事件·审计报告】CentOS Linux 7 软件源停服（2024 年 6 月）与 Karpenter v1 `expireAfter` 强制过期争议（#1750）

- **CentOS Linux 7 退市与活跃源下线（2024 年 6 月 30 日）**：CentOS 官方博客早在 2023 年 4 月公告 CentOS Linux 7 于 2024 年 6 月 30 日 EOL、不再发布更新并归档至 `vault.centos.org`[[22]](https://blog.centos.org/2023/04/end-dates-are-coming-for-centos-stream-8-and-centos-linux-7/)。活跃镜像列表下线后，依赖启动期 `yum` 拉取默认镜像源的遗留扩缩容组与构建流水线集体报错，直接印证第 3.3 节外部源 $`p = 100\%`$ 的扩容归零机制。
- **Karpenter v1 `expireAfter` 强制过期争议（`kubernetes-sigs/karpenter#1750`，2024 年 10 月 14 日提交，截至 2026 年 12 月仍 `open`）**：Karpenter v1 将 `expireAfter` 改为绕过 `NodePool` disruption budgets 的强制驱逐后，社区在 `#1750` 集中呼吁恢复受维护窗口预算约束的软过期机制，避免安全轮换在夜间、周末或业务高峰期不受控触发值班告警[[20]](https://karpenter.sh/docs/concepts/disruption/)[[26]](https://github.com/kubernetes-sigs/karpenter/issues/1750)。

### 5.4 【示意】大促 200 台突发扩容遭遇上游软件源抖动与 EBS 懒加载叠加推演

以下为按机制构造的示意场景，数字为算例。

某业务平台大促前维持 600 台日常节点：核心服务组沿用「裸 Ubuntu 镜像 + `user-data` 启动期 `apt` 拉包」，单机冷启动 480 s；新迁入的网关组虽已全烘焙（75 s 启动），但将日志盘与调试工具一并打入 256 GiB 臃肿根快照，仅开了 3 AZ FSR 而未设预置卷初始化速率。零点流量涌入，两组同时触发 200 台扩容：

1. **启动拉包组遭遇上游抖动**：外部包源突发间歇 503 使单机失效率升至 25.00%。按 `calc/04.py`，首波 200 台中 50.0 台失败，首波全成率 0.00%，期望经 4.741 轮、耗时 41.84 min 才补齐，大促最关键的前 15 分钟持续背负 50 台以上算力缺口。
2. **臃肿全烘焙组击穿 FSR 积分**：网关组 85 s 拉起 200 台，但 256 GiB 快照每 AZ 仅有 $`\min(10, 1024/256) = 4.0`$ 个 FSR 积分，3 AZ 合计仅 12 台即时初始化，其余 188 台（94.0%）回退 S3 懒加载；并发容器解压拉高磁盘读延迟并诱发探针超时震荡。

切入分层 Golden Image（根卷瘦身至 64 GiB、零公网包源依赖）并叠配 300 MiB/s 预置卷初始化速率或 Warm Pool 后，200 台首波 85 s 就绪、100% 期望完工时间收窄至 1.63 min（97.9 s），隔离公网源依赖并将卷初始化延迟收进可控边界。

---

## 第 6 章 · Runbook：镜像工厂门禁、扩容冷启动排障与 OS 波次升级操作清单

值班排障或月度审计按以下 12 项执行，算例复算统一运行 `python3 calc/04.py`。

- [ ] **审计 SSH 暴露与雪花漂移**：执行 `aws ec2 describe-security-groups --filters Name=ip-permission.to-port,Values=22 --query 'SecurityGroups[*].[GroupId,GroupName]'` 及 `kubectl get nodes -o custom-columns=NAME:.metadata.name,OS:.status.nodeInfo.osImage,KERNEL:.status.nodeInfo.kernelVersion,AGE:.metadata.creationTimestamp`。阈值：生产业务组常开 22 端口，或非升级期同节点池内核版本超 2 种即定为漂移缺陷，7 天内切入 Golden Image 替换并收口至受审计应急入口。
- [ ] **核验 `user-data` 体积与外部包源零依赖**：执行 `aws ec2 describe-launch-template-versions --launch-template-name <LT_NAME> --versions '$Latest' --query 'LaunchTemplateVersions[0].LaunchTemplateData.UserData' --output text | base64 -d | grep -nE 'apt-get|apt |yum |dnf |pip install|curl .*sh'`。阈值：原始字节超 12 KB（上限 16 KB）或命中外部包安装命令，将安装迁回离线 Packer/Image Builder 烘焙。
- [ ] **复算 200 台突发扩容耗时**：带入实测单机启动耗时运行 `python3 calc/04.py` 核对首波全成率与 100% 完工期望时间。阈值：突发扩容核心节点组单机启动超 120 s 或存在外部源依赖，在大促前完成全烘焙。
- [ ] **核查根卷容量与 EBS FSR 积分余量**：执行 `aws ec2 describe-images --image-ids <AMI_ID> --query 'Images[0].BlockDeviceMappings[*].[DeviceName,Ebs.VolumeSize,Ebs.SnapshotId]'` 与 `aws ec2 describe-fast-snapshot-restores --filters Name=state,Values=enabled,optimizing`。阈值：根快照超 64 GiB 需瘦身；单区 FSR 开启数达 4/5 立即清理旧快照；齐扩超 30 台的节点组叠配 100–300 MiB/s 预置初始化速率或 Warm Pools。
- [ ] **校验 CVE 阻断门禁与官方基线锁定**：核对 Packer `source_ami_filter.owners` 或 Image Builder Recipe 基础镜像 ARN 锁定官方账号 ID，抽查近 3 次构建的 Inspector/Trivy 扫描与 SBOM 归档。阈值：存在未阻断 Critical CVE 的流水线暂停分发至生产账号。
- [ ] **检查 ASG 模板编号锁定与自动回滚**：执行 `aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names <ASG_NAME> --query 'AutoScalingGroups[*].[AutoScalingGroupName,LaunchTemplate.Version]'`。阈值：绑定 `$Latest` 或 `$Default` 会废掉自动回滚，改为明确整数版本号并在刷新参数中显式开启 `AutoRollback: true`、`MinHealthyPercentage: 100` 与 CloudWatch 告警。
- [ ] **排查 Bottlerocket 范式冲突与小分区空间**：经控制容器执行 `apiclient get settings.updates`，并通过管理容器（`enter-admin-container`）执行 `df -h /.bottlerocket/rootfs/var/lib/bottlerocket`，同时核对 EKS MNG 是否装了 `brupop`。阈值：MNG 与 Brupop 共存立即停用其一；`/var/lib/bottlerocket` 超 75% 停止跨代原地升级，改走新 AMI 整机替换。
- [ ] **定位 `cloud-init` 首启慢或退化**：对启动超 120 s 实例执行 `aws ec2 get-console-output --instance-id <ID> --latest`，或在隔离机跑 `cloud-init status --long` 与 `cloud-init analyze blame`。阈值：单模块超 30 s 或状态 `degraded done`（退出码非 0），剥离对应启动期模块。
- [ ] **复算 1,000 节点波次与 PDB 排空**：升级前运行 `python3 calc/04.py` 核定 `[1%, 5%, 20%, 50%, 100%]` 渐进检查点与 Surge 配额；推进中监控 `kubectl get pdb -A -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,ALLOWED:.status.disruptionsAllowed`。阈值：`ALLOWED == 0` 卡死超 10 分钟或 `NotReady` 超 1% 暂停检查点并回滚。
- [ ] **审计镜像包年龄与 Karpenter `expireAfter`**：执行 `kubectl get nodepools -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.template.spec.expireAfter}{"\t"}{.spec.template.spec.terminationGracePeriod}{"\n"}{end}'` 并统计在服 AMI 构建日期。阈值：最老在服 AMI 超 35 天，或设了 `expireAfter` 却缺 `terminationGracePeriod` 时，补齐主动 AMI Drift 维护窗预算与排空上限。
- [ ] **演练高危 CVE 8.42 小时紧急重建通道**：每季度演练安全通告触发「2.00 h 烘焙扫描+金丝雀实机验收 → 渐进检查点推全舰队」与 HCP Packer 撤销联动。阈值：从触发到首波金丝雀上线超 3 小时，排查私有包代理缓存与跨区快照复制瓶颈。
- [ ] **按安全顺序废弃并注销过期 AMI**：先用 `aws ec2 describe-instances --filters Name=image-id,Values=<OLD_AMI> Name=instance-state-name,Values=pending,running` 与全账号 Launch Template 扫描确认引用归零；再 `aws ec2 enable-image-deprecation --image-id <OLD_AMI> --deprecate-at <UTC_ISO8601>` 观察 7 天，最后 `aws ec2 deregister-image --image-id <OLD_AMI>` 并清理快照。阈值：未确认模板引用归零前不直接注销，避免 `InvalidAMIID.NotFound` 阻断扩容。

---

## 延伸阅读

本书相邻与进阶篇目：

- 上一篇持续声明式控制循环与 CRD 代价：[PLT-03｜声明式底座｜声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价](./03-kubernetes-operators-crossplane.md)
- 下一篇交付流水线与控制面自依赖破局：[PLT-05｜交付与自依赖｜CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上](./05-cicd-pipeline-resilience.md)
- 业务容器层镜像分发与拉取风暴：[PLT-06｜交付与自依赖｜制品库、镜像分发与大规模拉取风暴：OCI Registry 高可用、限流熔断与 P2P 加速](./06-artifact-registry-image-distribution.md)
- Kubernetes 舰队升级、排空与 PDB 死锁：[PLT-10｜多集群平台｜Kubernetes 舰队升级与 API 弃用治理：原地升级 vs 蓝绿重建、节点滚动排空与 PDB 死锁](./10-k8s-fleet-upgrades-lifecycle.md)
- Surge 扩容与突发高峰的云配额及库存边界：[PLT-15｜容量与经济性｜云厂商配额、API 限流与弹性枯竭：库存不足、实例族替代矩阵与预留容量策略](./15-cloud-quotas-capacity-exhaustion.md)

兄弟书目交叉对照：

- 单机启动链路与内核热补丁边界：[SYS-09｜硬件与虚拟化｜启动链路与内核韧性：UEFI、systemd、kpatch 热补丁、kdump 与 Watchdog](https://zyaochen.github.io/sre-system/09-boot-kpatch-kdump/)
- 软件供应链 SLSA、SBOM 定界与部署验签：[SEC-16｜云原生与供应链｜软件供应链安全：依赖投毒路径、SLSA 构建等级、SBOM 漏洞定界、Sigstore 无密钥签名与部署验签](https://zyaochen.github.io/sre-security/16-supply-chain-slsa-sigstore/)
- 渐进发布与金丝雀序贯检验：[CTL-14｜变更控制｜渐进发布控制器：Argo Rollouts 与 Flagger 分析阶段、自动回滚判据与回滚本身的风险](https://zyaochen.github.io/sre-control/14-progressive-delivery-controllers/) 与 [CTL-15｜变更控制｜金丝雀的统计判定：样本量与功效、SPRT 与 mSPRT 序贯检验、多重比较与偷看问题](https://zyaochen.github.io/sre-control/15-canary-sequential-testing/)
- 声明式平台工程总览：[SRE-20｜云原生｜一切即代码：IaC、GitOps、策略即代码与平台工程](https://zyaochen.github.io/sre-runbook/20-everything-as-code/)

---

## 参考文献

[1] Martin Fowler. Snowflake Server (2012) [https://martinfowler.com/bliki/SnowflakeServer.html](https://martinfowler.com/bliki/SnowflakeServer.html)

[2] Martin Fowler. Phoenix Server (2012) [https://martinfowler.com/bliki/PhoenixServer.html](https://martinfowler.com/bliki/PhoenixServer.html)

[3] Kief Morris (via Martin Fowler's Bliki). Immutable Server (2013) [https://martinfowler.com/bliki/ImmutableServer.html](https://martinfowler.com/bliki/ImmutableServer.html)

[4] HashiCorp. Packer Documentation: Introduction to Packer (2025) [https://developer.hashicorp.com/packer/docs/intro](https://developer.hashicorp.com/packer/docs/intro)

[5] HashiCorp. Packer Amazon Integration: Amazon EBS Builder (amazon-ebs) (2025) [https://developer.hashicorp.com/packer/integrations/hashicorp/amazon/latest/components/builder/ebs](https://developer.hashicorp.com/packer/integrations/hashicorp/amazon/latest/components/builder/ebs)

[6] HashiCorp. HCP Packer Documentation: What is HCP Packer? (2025) [https://developer.hashicorp.com/hcp/docs/packer](https://developer.hashicorp.com/hcp/docs/packer)

[7] Amazon Web Services. EC2 Image Builder User Guide: What is Image Builder? (2025) [https://docs.aws.amazon.com/imagebuilder/latest/userguide/what-is-image-builder.html](https://docs.aws.amazon.com/imagebuilder/latest/userguide/what-is-image-builder.html)

[8] Amazon Web Services. EC2 Image Builder User Guide: Manage Lifecycle Policies for Image Builder Images (2025) [https://docs.aws.amazon.com/imagebuilder/latest/userguide/manage-image-lifecycles.html](https://docs.aws.amazon.com/imagebuilder/latest/userguide/manage-image-lifecycles.html)

[9] Amazon Web Services. Amazon EC2 User Guide: Run Commands When You Launch an EC2 Instance with User Data Input (2025) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/user-data.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/user-data.html)

[10] Canonical / cloud-init Contributors. cloud-init Documentation: Boot Stages (2025) [https://docs.cloud-init.io/en/latest/explanation/boot.html](https://docs.cloud-init.io/en/latest/explanation/boot.html)

[11] Amazon Web Services. Amazon EBS User Guide: Initialize Amazon EBS Volumes (2025) [https://docs.aws.amazon.com/ebs/latest/userguide/initalize-volume.html](https://docs.aws.amazon.com/ebs/latest/userguide/initalize-volume.html)

[12] Amazon Web Services. Amazon EBS User Guide: Amazon EBS Fast Snapshot Restore (2025) [https://docs.aws.amazon.com/ebs/latest/userguide/ebs-fast-snapshot-restore.html](https://docs.aws.amazon.com/ebs/latest/userguide/ebs-fast-snapshot-restore.html)

[13] Amazon Web Services. Amazon EBS User Guide: Amazon EBS Fast Snapshot Restore Volume Creation Credits (2025) [https://docs.aws.amazon.com/ebs/latest/userguide/volume-creation-credits.html](https://docs.aws.amazon.com/ebs/latest/userguide/volume-creation-credits.html)

[14] Amazon Web Services. Amazon EC2 Auto Scaling User Guide: Understand the Default Values for an Instance Refresh (2025) [https://docs.aws.amazon.com/autoscaling/ec2/userguide/understand-instance-refresh-default-values.html](https://docs.aws.amazon.com/autoscaling/ec2/userguide/understand-instance-refresh-default-values.html)

[15] Amazon Web Services. Amazon EC2 Auto Scaling User Guide: Add Checkpoints to an Instance Refresh (2025) [https://docs.aws.amazon.com/autoscaling/ec2/userguide/asg-adding-checkpoints-instance-refresh.html](https://docs.aws.amazon.com/autoscaling/ec2/userguide/asg-adding-checkpoints-instance-refresh.html)

[16] Amazon Web Services. Amazon EC2 Auto Scaling User Guide: Undo Changes with a Manual or Auto Rollback (2025) [https://docs.aws.amazon.com/autoscaling/ec2/userguide/instance-refresh-rollback.html](https://docs.aws.amazon.com/autoscaling/ec2/userguide/instance-refresh-rollback.html)

[17] Amazon Web Services. Amazon EC2 User Guide: Deprecate an Amazon EC2 AMI (2025) [https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ami-deprecate.html](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ami-deprecate.html)

[18] AWS / Bottlerocket Contributors. Bottlerocket Security Features (SECURITY_FEATURES.md) (2025) [https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md](https://github.com/bottlerocket-os/bottlerocket/blob/develop/SECURITY_FEATURES.md)

[19] Sidero Labs. Talos Linux Documentation: Architecture (2026) [https://docs.siderolabs.com/talos/v1.14/learn-more/architecture](https://docs.siderolabs.com/talos/v1.14/learn-more/architecture)

[20] Kubernetes SIGs / Karpenter. Karpenter Documentation: Disruption (2025) [https://karpenter.sh/docs/concepts/disruption/](https://karpenter.sh/docs/concepts/disruption/)

[21] U.S. Securities and Exchange Commission. Order Instituting Administrative and Cease-and-Desist Proceedings: In the Matter of Knight Capital Americas LLC, Release No. 34-70694, File No. 3-15570 (2013) [https://www.sec.gov/files/litigation/admin/2013/34-70694.pdf](https://www.sec.gov/files/litigation/admin/2013/34-70694.pdf)

[22] CentOS Project. End Dates Are Coming for CentOS Stream 8 and CentOS Linux 7 (2023) [https://blog.centos.org/2023/04/end-dates-are-coming-for-centos-stream-8-and-centos-linux-7/](https://blog.centos.org/2023/04/end-dates-are-coming-for-centos-stream-8-and-centos-linux-7/)

[23] Bottlerocket OS Contributors. GitHub Issue #4135: 1.21.0 Status 500 when PATCHing /settings?tx=bottlerocket-launch (2024) [https://github.com/bottlerocket-os/bottlerocket/issues/4135](https://github.com/bottlerocket-os/bottlerocket/issues/4135)

[24] Bottlerocket OS Contributors. GitHub Issue #2589: Bottlerocket Migration Eats All Available Disk Space from Old Version (2022) [https://github.com/bottlerocket-os/bottlerocket/issues/2589](https://github.com/bottlerocket-os/bottlerocket/issues/2589)

[25] Bottlerocket Update Operator Contributors. GitHub Issue #705: Upgrade Managed Node Groups AMI ID without Restarting Nodes (2024) [https://github.com/bottlerocket-os/bottlerocket-update-operator/issues/705](https://github.com/bottlerocket-os/bottlerocket-update-operator/issues/705)

[26] Karpenter Contributors. GitHub Issue #1750: v1 — Bring Back a "Soft Expiration" Mechanism (2024) [https://github.com/kubernetes-sigs/karpenter/issues/1750](https://github.com/kubernetes-sigs/karpenter/issues/1750)

---

上一篇：[PLT-03｜声明式底座｜声明式云资源控制器：Crossplane、ACK 与 CRD 规模化的控制面代价](./03-kubernetes-operators-crossplane.md) · [目录](./README.md) · 下一篇：[PLT-05｜交付与自依赖｜CI/CD 流水线可用性与自依赖破局：当发布系统挂在事故同一条船上](./05-cicd-pipeline-resilience.md)
