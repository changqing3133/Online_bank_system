# -*- coding: utf-8 -*-
"""
模块名称: crypto_vault.py
模块功能: 【选做要求2】实现用户卡号和密码的密文文件存储与加解密验证机制。
核心技术: 使用 PBKDF2-HMAC-SHA256 密钥派生函数 + Fernet (AES-128-CBC + HMAC-SHA256)
          对凭证文件进行全量认证加密存储；同时结合链地址法哈希表对解密后的凭证建立内存索引，
          保证登录校验既有完整的“密文读取 -> 解密 -> 校验”流程，又具备 O(1) 的查找效率。
"""

import base64
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.core.config import settings


class EncryptedCredentialVault:
    """
    加密凭证保险箱类。

    负责将所有银行用户的卡号、密码与角色以密文形式持久化到磁盘文件中，
    在账号验证、新用户开户以及修改密码时执行加解密与密文文件同步。
    """

    # PBKDF2 密钥派生使用的固定项目盐值（字节串）
    _KDF_SALT: bytes = b"StarBank_Algorithm_Course_Salt_2026"

    # PBKDF2 迭代次数，提升暴力破解成本
    _KDF_ITERATIONS: int = 120_000

    def __init__(self, vault_path: Optional[str] = None, master_secret: Optional[str] = None) -> None:
        """
        初始化加密凭证保险箱实例。

        Args:
            vault_path: 密文文件存储路径；若为 None 则使用全局配置路径。
            master_secret: 用于派生对称密钥的主口令；若为 None 则使用全局配置主口令。

        Returns:
            None
        """
        # 密文文件路径对象
        self.vault_path: Path = Path(vault_path or settings.CREDENTIAL_VAULT_PATH)
        # 确保父级目录存在
        self.vault_path.parent.mkdir(parents=True, exist_ok=True)
        # 用于派生 AES/Fernet 密钥的主口令
        self._master_secret: str = master_secret or settings.VAULT_MASTER_SECRET
        # 派生后的 Fernet 加解密器实例
        self._fernet: Fernet = self._build_fernet_cipher(self._master_secret)

    def _build_fernet_cipher(self, master_secret: str) -> Fernet:
        """
        通过 PBKDF2-HMAC-SHA256 从主口令派生 32 字节密钥并构建 Fernet 加解密器。

        Args:
            master_secret: 主口令明文字符串。

        Returns:
            Fernet: 初始化完成的 Fernet 对称加解密实例。
        """
        # 配置 PBKDF2 密钥派生器
        kdf: PBKDF2HMAC = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=self._KDF_SALT,
            iterations=self._KDF_ITERATIONS,
        )
        # 派生 32 字节原始密钥并进行 URL-safe Base64 编码
        derived_key: bytes = base64.urlsafe_b64encode(
            kdf.derive(master_secret.encode("utf-8"))
        )
        return Fernet(derived_key)

    def encrypt_record_field(self, plaintext: str) -> str:
        """
        对单个敏感字段（如卡号或密码）执行对称加密，返回密文字符串。

        Args:
            plaintext: 待加密的明文字符串。

        Returns:
            str: Base64 编码的 Fernet 密文令牌字符串。
        """
        # 将明文编码为字节并加密
        encrypted_bytes: bytes = self._fernet.encrypt(plaintext.encode("utf-8"))
        return encrypted_bytes.decode("utf-8")

    def decrypt_record_field(self, ciphertext: str) -> str:
        """
        对单个密文字段执行解密，还原明文字符串。

        Args:
            ciphertext: Fernet 加密后的密文字符串。

        Returns:
            str: 解密后的原始明文字符串。
        """
        # 解密并解码为 UTF-8 字符串
        decrypted_bytes: bytes = self._fernet.decrypt(ciphertext.encode("utf-8"))
        return decrypted_bytes.decode("utf-8")

    def save_credentials(self, records: List[Dict[str, str]]) -> None:
        """
        将所有用户的卡号与密码记录加密后写入密文文件。

        采用双层加密策略：
        1. 每条记录中的 card_number 与 password 字段单独加密；
        2. 整份 JSON 载荷再整体加密写入磁盘文件，杜绝任何明文泄露。

        Args:
            records: 用户凭证列表，每项包含 card_number、password、role、username。

        Returns:
            None
        """
        # 逐条构造字段级密文记录
        encrypted_entries: List[Dict[str, str]] = []
        for item in records:
            encrypted_entries.append(
                {
                    "card_cipher": self.encrypt_record_field(item["card_number"]),
                    "password_cipher": self.encrypt_record_field(item["password"]),
                    "role": item.get("role", "customer"),
                    "username": item.get("username", ""),
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
            )

        # 组装文件级载荷并执行整体加密
        payload_dict: Dict[str, Any] = {
            "version": "1.0",
            "algorithm": "PBKDF2-HMAC-SHA256 + Fernet(AES-128-CBC + HMAC-SHA256)",
            "count": len(encrypted_entries),
            "entries": encrypted_entries,
        }
        serialized_bytes: bytes = json.dumps(payload_dict, ensure_ascii=False).encode("utf-8")
        file_ciphertext: bytes = self._fernet.encrypt(serialized_bytes)

        # 使用临时文件原子替换写入，防止写入中断导致密文文件损坏
        temp_path: Path = self.vault_path.with_suffix(".tmp")
        temp_path.write_bytes(file_ciphertext)
        os.replace(temp_path, self.vault_path)

    def load_decrypted_credentials(self) -> List[Dict[str, str]]:
        """
        读取密文文件并执行完整解密流程，还原所有用户的卡号与密码记录。

        Args:
            无

        Returns:
            List[Dict[str, str]]: 解密后的凭证字典列表（含 card_number、password、role、username）。
        """
        if not self.vault_path.exists():
            return []

        # 第一步：读取磁盘密文文件并执行文件级解密
        raw_ciphertext: bytes = self.vault_path.read_bytes()
        try:
            decrypted_json: bytes = self._fernet.decrypt(raw_ciphertext)
        except InvalidToken as exc:
            raise RuntimeError("密文凭证文件解密失败：密钥不匹配或文件被篡改。") from exc

        payload_dict: Dict[str, Any] = json.loads(decrypted_json.decode("utf-8"))
        entries: List[Dict[str, str]] = payload_dict.get("entries", [])

        # 第二步：逐条执行字段级解密，还原卡号与密码
        plain_records: List[Dict[str, str]] = []
        for entry in entries:
            plain_records.append(
                {
                    "card_number": self.decrypt_record_field(entry["card_cipher"]),
                    "password": self.decrypt_record_field(entry["password_cipher"]),
                    "role": entry.get("role", "customer"),
                    "username": entry.get("username", ""),
                }
            )
        return plain_records

    def upsert_credential(
        self, card_number: str, plain_password: str, role: str, username: str
    ) -> None:
        """
        在密文文件中新增或更新指定卡号的密码凭证。

        Args:
            card_number: 用户银行卡号。
            plain_password: 新的明文密码。
            role: 用户角色（"admin" 或 "customer"）。
            username: 用户姓名。

        Returns:
            None
        """
        # 先解密读取现有凭证列表
        existing_records: List[Dict[str, str]] = self.load_decrypted_credentials()
        # 标记是否命中已有卡号
        updated: bool = False
        for record in existing_records:
            if record["card_number"] == card_number:
                record["password"] = plain_password
                record["role"] = role
                record["username"] = username
                updated = True
                break

        # 若为新开户用户，则追加至凭证列表
        if not updated:
            existing_records.append(
                {
                    "card_number": card_number,
                    "password": plain_password,
                    "role": role,
                    "username": username,
                }
            )

        # 重新加密写回磁盘密文文件
        self.save_credentials(existing_records)

    def verify_credential_from_file(self, card_number: str, plain_password: str) -> Tuple[bool, bool]:
        """
        直接从密文文件解密并验证指定卡号与密码是否匹配。

        Args:
            card_number: 待验证的银行卡号。
            plain_password: 待验证的明文密码。

        Returns:
            Tuple[bool, bool]: 二元组 (card_exists, password_matched)，
                               分别表示卡号是否存在于密文文件、密码是否一致。
        """
        # 读取并解密密文文件中的所有凭证
        records: List[Dict[str, str]] = self.load_decrypted_credentials()
        for record in records:
            if record["card_number"] == card_number:
                # 卡号存在，比对解密后的密码
                is_match: bool = record["password"] == plain_password
                return True, is_match
        return False, False

    def get_vault_audit_info(self) -> Dict[str, Any]:
        """
        获取密文凭证文件的安全审计元数据与部分密文片段预览（供管理员查看）。

        Args:
            无

        Returns:
            Dict[str, Any]: 包含文件路径、大小、记录条数、加密算法及密文样本的字典。
        """
        if not self.vault_path.exists():
            return {
                "exists": False,
                "file_path": str(self.vault_path),
                "file_size_bytes": 0,
                "record_count": 0,
                "algorithm": "PBKDF2-HMAC-SHA256 + Fernet(AES-128-CBC + HMAC-SHA256)",
                "ciphertext_preview": "",
            }

        # 读取磁盘上的原始密文字节
        raw_bytes: bytes = self.vault_path.read_bytes()
        # 解密外层以获取统计条数（不向前端暴露明文密码）
        decrypted_outer: Dict[str, Any] = json.loads(
            self._fernet.decrypt(raw_bytes).decode("utf-8")
        )
        # 截取前 160 个字符作为密文文件外层预览
        preview_text: str = raw_bytes.decode("utf-8", errors="ignore")[:160] + "..."
        return {
            "exists": True,
            "file_path": str(self.vault_path),
            "file_size_bytes": len(raw_bytes),
            "record_count": int(decrypted_outer.get("count", 0)),
            "algorithm": decrypted_outer.get("algorithm", ""),
            "ciphertext_preview": preview_text,
        }


# 全局加密凭证保险箱单例
credential_vault: EncryptedCredentialVault = EncryptedCredentialVault()
