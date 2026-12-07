# -*- coding: utf-8 -*-
"""
模块名称: sorting.py
模块功能: 手动实现经典排序算法——归并排序（Merge Sort）与快速排序（Quick Sort）。
应用场景:
  1. 归并排序（稳定排序，时间复杂度 O(n log n)）：用于对账户交易历史记录按时间/金额排序，
     保持同一时刻发生的交易相对顺序不变。
  2. 快速排序（平均时间复杂度 O(n log n)）：用于对理财产品超市按预期收益率、起购金额、
     风险等级快速排序，以及管理员对 100+ 储户按余额排行。
"""

from typing import Any, Callable, List, TypeVar

# 泛型类型变量，支持对任意字典或对象列表排序
T = TypeVar("T")


def merge_sort(
    items: List[T],
    key_func: Callable[[T], Any],
    reverse: bool = False,
) -> List[T]:
    """
    稳定归并排序算法（分治策略，时间复杂度 O(n log n)，空间复杂度 O(n)）。

    Args:
        items: 待排序的数据元素列表。
        key_func: 从单个元素中提取排序比较键的回调函数。
        reverse: 是否按降序排列；False 为升序，True 为降序。

    Returns:
        List[T]: 排序后的新列表（不修改原始输入列表）。
    """
    # 递归基准条件：长度小于等于 1 的列表天然有序
    total_len: int = len(items)
    if total_len <= 1:
        return list(items)

    # 分治拆分：将序列从中点切分为左右两个子序列并递归排序
    mid_index: int = total_len // 2
    left_sorted: List[T] = merge_sort(items[:mid_index], key_func=key_func, reverse=reverse)
    right_sorted: List[T] = merge_sort(items[mid_index:], key_func=key_func, reverse=reverse)

    # 合并两个有序子序列
    return _merge_two_sorted_lists(left_sorted, right_sorted, key_func=key_func, reverse=reverse)


def _merge_two_sorted_lists(
    left: List[T],
    right: List[T],
    key_func: Callable[[T], Any],
    reverse: bool,
) -> List[T]:
    """
    合并两个已经有序的子列表，保证排序稳定性。

    Args:
        left: 左侧有序列表。
        right: 右侧有序列表。
        key_func: 排序比较键提取函数。
        reverse: 是否降序排列。

    Returns:
        List[T]: 合并后的整体有序列表。
    """
    # 存放合并结果的列表
    merged: List[T] = []
    # 左右子列表的双指针索引
    left_ptr: int = 0
    right_ptr: int = 0
    left_len: int = len(left)
    right_len: int = len(right)

    # 双指针逐一比较并按序归并
    while left_ptr < left_len and right_ptr < right_len:
        left_key: Any = key_func(left[left_ptr])
        right_key: Any = key_func(right[right_ptr])

        # 相等时优先取左侧元素，确保归并排序的稳定性
        take_left: bool = (left_key >= right_key) if reverse else (left_key <= right_key)
        if take_left:
            merged.append(left[left_ptr])
            left_ptr += 1
        else:
            merged.append(right[right_ptr])
            right_ptr += 1

    # 将剩余未扫描完的元素追加至结果尾部
    if left_ptr < left_len:
        merged.extend(left[left_ptr:])
    if right_ptr < right_len:
        merged.extend(right[right_ptr:])
    return merged


def quick_sort(
    items: List[T],
    key_func: Callable[[T], Any],
    reverse: bool = False,
) -> List[T]:
    """
    三路划分快速排序算法（平均时间复杂度 O(n log n)，对大量重复键值表现优异）。

    Args:
        items: 待排序的元素列表。
        key_func: 提取排序键值的回调函数。
        reverse: 是否降序排列；False 为升序，True 为降序。

    Returns:
        List[T]: 排序后的新列表。
    """
    # 基准条件：空列表或单元素列表直接返回副本
    total_len: int = len(items)
    if total_len <= 1:
        return list(items)

    # 选取中点元素作为枢轴（Pivot），避免在已基本有序的数据上退化为 O(n^2)
    pivot_item: T = items[total_len // 2]
    pivot_key: Any = key_func(pivot_item)

    # 三路划分列表：小于枢轴、等于枢轴、大于枢轴
    smaller: List[T] = []
    equal: List[T] = []
    larger: List[T] = []

    for elem in items:
        elem_key: Any = key_func(elem)
        if elem_key < pivot_key:
            smaller.append(elem)
        elif elem_key > pivot_key:
            larger.append(elem)
        else:
            equal.append(elem)

    # 按升序或降序递归拼接三部分结果
    if reverse:
        return (
            quick_sort(larger, key_func=key_func, reverse=True)
            + equal
            + quick_sort(smaller, key_func=key_func, reverse=True)
        )
    return (
        quick_sort(smaller, key_func=key_func, reverse=False)
        + equal
        + quick_sort(larger, key_func=key_func, reverse=False)
    )
