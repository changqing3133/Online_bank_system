# -*- coding: utf-8 -*-
"""
模块名称: hash_index.py
模块功能: 手动实现基于“链地址法（Separate Chaining）”与动态扩容机制的哈希表数据结构。
应用场景: 在网上银行系统中，用于对 100+ 储户的银行卡号建立内存快速索引，
          实现平均时间复杂度 O(1) 的卡号检索与凭证定位。
"""

from typing import Any, List, Optional, Tuple


class _HashNode:
    """
    哈希桶链表节点类。

    用于解决哈希冲突，当多个不同卡号映射到同一槽位时通过单向链表串联存储。
    """

    def __init__(self, key: str, value: Any, next_node: Optional["_HashNode"] = None) -> None:
        """
        初始化哈希链表节点。

        Args:
            key: 键字符串（如银行卡号）。
            value: 与键关联的值对象（如用户摘要或凭证记录）。
            next_node: 指向同一桶中下一个节点的引用。

        Returns:
            None
        """
        # 节点存储的键（银行卡号）
        self.key: str = key
        # 节点存储的值对象
        self.value: Any = value
        # 指向下一个冲突节点的指针
        self.next: Optional["_HashNode"] = next_node


class ChainingHashTable:
    """
    链地址法哈希表（支持装载因子监控与 2 倍自动扩容）。

    采用多项式滚动哈希（Polynomial Rolling Hash）将银行卡号字符串映射到桶索引，
    当装载因子超过 0.75 时自动倍增桶数组容量并执行重哈希（Rehash）。
    """

    # 触发动态扩容的最大装载因子阈值
    MAX_LOAD_FACTOR: float = 0.75

    # 多项式滚动哈希基数（质数，减少卡号数字串冲突）
    HASH_BASE: int = 131

    def __init__(self, initial_capacity: int = 256) -> None:
        """
        初始化哈希表实例。

        Args:
            initial_capacity: 初始哈希桶数组长度，默认为 256（满足 100+ 储户低冲突需求）。

        Returns:
            None
        """
        # 当前桶数组容量
        self._capacity: int = max(16, initial_capacity)
        # 哈希桶数组，每个槽位存放链表头节点或 None
        self._buckets: List[Optional[_HashNode]] = [None] * self._capacity
        # 当前已存储的键值对总数
        self._size: int = 0

    def _compute_hash_index(self, key: str, capacity: int) -> int:
        """
        使用多项式滚动哈希计算字符串键对应的桶下标。

        Args:
            key: 待计算哈希值的字符串键。
            capacity: 当前桶数组长度。

        Returns:
            int: 区间 [0, capacity - 1] 内的整数桶下标。
        """
        # 累积哈希值变量
        hash_value: int = 0
        for char in key:
            # H = (H * 131 + ord(c)) % capacity
            hash_value = (hash_value * self.HASH_BASE + ord(char)) % capacity
        return hash_value

    def _rehash(self) -> None:
        """
        将桶数组扩容为原来的 2 倍，并将所有已有节点重新分布到新桶中。

        Args:
            无

        Returns:
            None
        """
        # 计算扩容后的新容量并分配空桶数组
        new_capacity: int = self._capacity * 2
        new_buckets: List[Optional[_HashNode]] = [None] * new_capacity

        # 遍历旧桶中的全部链表节点，重新计算新下标并采用头插法迁入
        for head in self._buckets:
            current: Optional[_HashNode] = head
            while current is not None:
                next_node: Optional[_HashNode] = current.next
                new_index: int = self._compute_hash_index(current.key, new_capacity)
                current.next = new_buckets[new_index]
                new_buckets[new_index] = current
                current = next_node

        # 更新内部桶数组与容量
        self._capacity = new_capacity
        self._buckets = new_buckets

    def put(self, key: str, value: Any) -> None:
        """
        插入或更新键值对；若插入后超过装载因子阈值则触发扩容。

        Args:
            key: 银行卡号字符串键。
            value: 关联的用户信息或凭证值。

        Returns:
            None
        """
        # 计算目标桶下标
        bucket_index: int = self._compute_hash_index(key, self._capacity)
        current: Optional[_HashNode] = self._buckets[bucket_index]

        # 遍历桶内链表，若键已存在则直接更新值
        while current is not None:
            if current.key == key:
                current.value = value
                return
            current = current.next

        # 键不存在，采用头插法插入新节点
        new_node: _HashNode = _HashNode(key, value, self._buckets[bucket_index])
        self._buckets[bucket_index] = new_node
        self._size += 1

        # 检查装载因子是否超限，必要时执行扩容重哈希
        if (self._size / self._capacity) > self.MAX_LOAD_FACTOR:
            self._rehash()

    def get(self, key: str) -> Optional[Any]:
        """
        根据键检索对应的值，平均时间复杂度为 O(1)。

        Args:
            key: 待查询的银行卡号键。

        Returns:
            Optional[Any]: 若找到则返回对应值对象，否则返回 None。
        """
        # 定位所属桶并顺序扫描桶内短链表
        bucket_index: int = self._compute_hash_index(key, self._capacity)
        current: Optional[_HashNode] = self._buckets[bucket_index]
        while current is not None:
            if current.key == key:
                return current.value
            current = current.next
        return None

    def delete(self, key: str) -> bool:
        """
        从哈希表中删除指定键对应的节点。

        Args:
            key: 待删除的键字符串。

        Returns:
            bool: 删除成功返回 True，若键不存在则返回 False。
        """
        bucket_index: int = self._compute_hash_index(key, self._capacity)
        current: Optional[_HashNode] = self._buckets[bucket_index]
        previous: Optional[_HashNode] = None

        # 查找目标节点并维护前驱指针
        while current is not None:
            if current.key == key:
                if previous is None:
                    self._buckets[bucket_index] = current.next
                else:
                    previous.next = current.next
                self._size -= 1
                return True
            previous = current
            current = current.next
        return False

    def items(self) -> List[Tuple[str, Any]]:
        """
        导出哈希表中所有键值对列表。

        Args:
            无

        Returns:
            List[Tuple[str, Any]]: 包含全部 (key, value) 元组的列表。
        """
        result: List[Tuple[str, Any]] = []
        for head in self._buckets:
            current: Optional[_HashNode] = head
            while current is not None:
                result.append((current.key, current.value))
                current = current.next
        return result

    def __len__(self) -> int:
        """
        返回哈希表中当前存储的元素总数。

        Args:
            无

        Returns:
            int: 键值对数量。
        """
        return self._size
