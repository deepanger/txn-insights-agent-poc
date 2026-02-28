About Dataset  关于数据集
CONTEXT  上下文

========================================

[ Paper describing generation of data and uses of it -- Also to appear at Neurips'2023 ]
[ 论文描述数据生成及其用途 -- 也将出现在 Neurips'2023 ]
[ Github Site with GNN Models to Predict Laundering ]
[ Github 站点，包含用于预测洗钱的 GNN 模型 ]
[ Provably Powerful Graph Neural Networks for Directed Multigraphs ] Paper with more detailed description of the GNN models.
[ 针对有向多图的可证明强大的图神经网络 ] 论文对 GNN 模型有更详细的描述。
If use the datasets and code and publish papers, we would appreciate if you cite these works.
如果您使用数据集和代码并发表论文，我们将不胜感激，如果您引用这些作品。
========================================


Money laundering is a multi-billion dollar issue. Detection of laundering is very difficult. Most automated algorithms have a high false positive rate: legitimate transactions incorrectly flagged as laundering. The converse is also a major problem -- false negatives, i.e. undetected laundering transactions. Naturally, criminals work hard to cover their tracks.
洗钱是一个涉及数十亿美元的问题。检测洗钱活动非常困难。大多数自动化算法具有很高的误报率：合法交易被错误地标记为洗钱。反之，这也是一个主要问题——漏报，即未被检测到的洗钱交易。当然，犯罪分子会努力掩盖他们的行踪。

Access to real financial transaction data is highly restricted -- for both proprietary and privacy reasons. Even when access is possible, it is problematic to provide a correct tag (laundering or legitimate) to each transaction -- as noted above. This synthetic transaction data from IBM avoids these problems.
获取真实金融交易数据受到高度限制——既有专有原因，也有隐私原因。即使能够获取，为每笔交易正确打上标签（洗钱或合法）也存在问题——如上所述。来自 IBM 的合成交易数据避免了这些问题。

The data provided here is based on a virtual world inhabited by individuals, companies, and banks. Individuals interact with other individuals and companies. Likewise, companies interact with other companies and with individuals. These interactions can take many forms, e.g. purchase of consumer goods and services, purchase orders for industrial supplies, payment of salaries, repayment of loans, and more. These financial transactions are generally conducted via banks, i.e. the payer and receiver both have accounts, with accounts taking multiple forms from checking to credit cards to bitcoin.
这里提供的数据基于一个由个人、公司和银行组成的虚拟世界。个人之间以及个人与公司之间进行互动。同样，公司之间以及公司与个人之间也进行互动。这些互动可以有多种形式，例如购买消费品和服务、购买工业用品的订单、支付工资、偿还贷款等。这些金融交易通常通过银行进行，即付款人和收款人双方都有账户，账户形式多样，从支票账户到信用卡账户再到比特币账户。

Some (small) fraction of the individuals and companies in the generator model engage in criminal behavior -- such as smuggling, illegal gambling, extortion, and more. Criminals obtain funds from these illicit activities, and then try to hide the source of these illicit funds via a series of financial transactions. Such financial transactions to hide illicit funds constitute laundering. Thus, the data available here is labelled and can be used for training and testing AML (Anti Money Laundering) models and for other purposes.
生成器模型中的一部分（较小）个人和公司从事犯罪行为——例如走私、非法赌博、敲诈勒索等。罪犯通过这些非法活动获得资金，然后试图通过一系列金融交易隐藏这些非法资金的来源。用于隐藏非法资金的金融交易构成洗钱。因此，此处可用的数据已标记，可用于训练和测试反洗钱（AML）模型以及其他用途。

The data generator that created the data here not only models illicit activity, but also tracks funds derived from illicit activity through arbitrarily many transactions -- thus creating the ability to label laundering transactions many steps removed from their illicit source. With this foundation, it is straightforward for the generator to label individual transactions as laundering or legitimate.
在此处创建数据的生成器不仅模拟了非法活动，还通过任意多笔交易追踪非法活动产生的资金——从而能够标记与其非法来源相距多步的洗钱交易。基于这一基础，生成器可以轻松地将单个交易标记为洗钱或合法。

Note that this IBM generator models the entire money laundering cycle:
请注意，此 IBM 生成器模拟了整个洗钱周期：

Placement: Sources like smuggling of illicit funds.
放置：例如走私非法资金等来源。
Layering: Mixing the illicit funds into the financial system.
分层：将非法资金混入金融系统。
Integration: Spending the illicit funds.
整合：使用非法资金。
As another capability possible only with synthetic data, note that a real bank or other institution typically has access to only a portion of the transactions involved in laundering: the transactions involving that bank. Transactions happening at other banks or between other banks are not seen. Thus, models built on real transactions from one institution can have only a limited view of the world.
作为仅能通过合成数据实现的另一种能力，请注意，真正的银行或其他机构通常只能接触到涉及洗钱的部分交易：即涉及该银行本身的事务。发生在其他银行或银行之间的交易则不会被看到。因此，基于一个机构真实交易建立的模型，其所能看到的全球情况将仅限于有限范围。

By contrast these synthetic transactions contain an entire financial ecosystem. Thus it may be possible to create laundering detection models that undertand the broad sweep of transactions across institutions, but apply those models to make inferences only about transactions at a particular bank.
相比之下，这些合成交易包含了整个金融生态系统。因此，有可能创建能够理解跨机构交易全貌的洗钱检测模型，但将这些模型应用于仅推断特定银行的交易。

As another point of reference, IBM previously released data from a very early version of this data generator:
作为另一个参考点，IBM 之前发布过这个数据生成器的一个非常早期的版本：
https://ibm.box.com/v/AML-Anti-Money-Laundering-Data

The generator has been made significantly more robust since that previous data was released, and these transactions reflect improved realism, bug fixes, and other improvements compared to the previous release.
自上次发布数据以来，该生成器已经得到了显著增强，这些交易反映了与之前版本相比的改进的现实性、错误修复以及其他改进。

Credit card transaction data labeled for fraud and built using a related generator is also available on Kaggle:
此外，Kaggle 上也有使用相关生成器构建的、标记了欺诈的信用卡交易数据：
https://www.kaggle.com/datasets/ealtman2019/credit-card-transactions

CONTENT  内容

We release 6 datasets here divided into two groups of three:
我们在此发布 6 个数据集，分为三组：每组三个

Group HI has a relatively higher illicit ratio (more laundering).
组 HI 的非法比例相对较高（洗钱活动较多）
Group LI has a relatively lower illicit ratio (less laundering).
组 LI 的非法比例相对较低（洗钱活动较少）
Both HI and LI internally have three sets of data: small, medium, and large. The goal is to support a broad degree of modeling and computational resources. All of these datasets are independent, e.g. the small datasets are not a subset of the medium datasets. However, each of the six individual datasets can be subset chronologically for train, validate, and test. we have found a 60% / 20% / 20% division to be effective, and encourage others to follow this division.
HI 和 LI 内部都有三组数据：小、中、大。目的是支持广泛的建模和计算资源。所有这些数据集都是独立的，例如，小数据集不是中等数据集的子集。然而，每个六份数据集都可以按时间顺序进行子集划分，用于训练、验证和测试。我们发现 60% / 20% / 20%的划分是有效的，并鼓励其他人也采用这种划分。

This table has some additional statistics about the six datasets:
这张表格提供了关于六个数据集的一些额外统计数据：

```
..                                  SMALL           MEDIUM           LARGE
..                                  HI     LI        HI      LI       HI       LI
.. Date Range HI + LI (2022)         Sep 1-10         Sep 1-16        Aug 1 - Nov 5
.. # of Days Spanned                 10     10        16      16       97       97
.. # of Bank Accounts               515K   705K     2077K   2028K    2116K    2064K
.. # of Transactions                  5M     7M       32M     31M      180M    176M
.. # of Laundering Transactions     5.1K   4.0K       35K     16K      223K    100K
.. Laundering Rate (1 per N Trans)  981   1942       905    1948       807     1750
```
Note that the "Date Range" provided is "primary" period of transaction activity. In the discussion Marco Pianta observed that there are some transactions after the specified date period, and that those transactions are all laundering. Please see the response to Marco for a fuller description of this situation and how to deal with it. We thank Marco for raising this issue.

Finally, we provide two files for each of the six datasets:
最后，我们为每个六份数据集提供两个文件：

A. A list of transactions in CSV format
A. CSV 格式的交易列表

B. A text file list of laundering transactions following one of 8 particular patterns introduced by Suzumura and Kanezashi in their AMLSim simulator.
B. 一个文本文件列表，包含符合 Suzumura 和 Kanezashi 在其 AMLSim 模拟器中引入的 8 种特定模式的洗钱交易。

We note that not all laundering in the data follows one of these 8 patterns. As with other aspects of this data noted above, knowing all the transcation involved in particular laundering patterns is an immense challenge with real data.
我们注意到数据中的洗钱行为并非都遵循这 8 种模式。正如上述数据的其他方面一样，要了解特定洗钱模式中涉及的所有交易，在真实数据中是一项巨大的挑战。

Here is a list of the 12 files provided:
以下是提供的 12 个文件列表：

1a. HI-Small_Trans.csv Transactions
1a. HI-Small_Trans.csv 交易
1b. HI-Small_Patterns.txt Laundering Pattern Transactions
1b. HI-Small_Patterns.txt 洗钱模式交易

2a. HI-Medium_Trans.csv Transactions
2a. HI-Medium_Trans.csv 交易
2b. HI-Medium_Patterns.txt Laundering Pattern Transactions
2b. HI-Medium_Patterns.txt 洗钱模式交易

3a. HI-Large_Trans.csv Transactions
3a. HI-Large_Trans.csv 交易
3b. HI-Large_Patterns.txt Laundering Pattern Transactions
3b. HI-Large_Patterns.txt 洗钱模式交易

4a. LI-Small_Trans.csv Transactions
4a. LI-Small_Trans.csv 交易
4b. LI-Small_Patterns.txt Laundering Pattern Transactions
4b. LI-Small_Patterns.txt 洗钱模式交易

5a. LI-Medium_Trans.csv Transactions
5a. LI-Medium_Trans.csv 交易
5b. LI-Medium_Patterns.txt Laundering Pattern Transactions
5b. LI-Medium_Patterns.txt 洗钱模式交易

6a. LI-Large_Trans.csv Transactions
6a. LI-Large_Trans.csv 交易
6b. LI-Large_Patterns.txt Laundering Pattern Transactions
6b. LI-Large_Patterns.txt 洗钱模式交易

FEEDBACK

We look forward to models and other analysis of this data. We also look forward to discussion, comments, and questions. We also have much larger datasets available. If you are interested, please contact us (ealtman@us.ibm.com).
我们期待看到基于这些数据的模型和其他分析结果。我们也期待讨论、评论和问题。我们还拥有更多更大的数据集。如果您感兴趣，请联系我们（ealtman@us.ibm.com）。