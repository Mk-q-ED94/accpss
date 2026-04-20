#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿里百炼 Coding Plan 抢购脚本 - Safari 版
使用 macOS 自带的 Safari 浏览器，无需安装 Chrome

依赖：pip3 install selenium

使用前准备：
1. 启用 Safari 自动化：Safari -> 偏好设置 -> 高级 -> 勾选"显示开发菜单"
2. 开发菜单 -> 允许自动化
3. 运行脚本，在 Safari 中登录
"""

from selenium import webdriver
from selenium.webdriver.safari.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import time
import sys
import os
from datetime import datetime, timedelta

# ============== 配置区域 ==============
CONFIG = {
    # 产品页面 URL
    "PRODUCT_URL": "https://bailian.console.aliyun.com/",
    
    # 抢购时间
    "BUY_HOUR": 9,
    "BUY_MINUTE": 30,
    
    # 检查间隔（秒）
    "CHECK_INTERVAL": 1.0,
    
    # 最大运行时间（分钟）
    "MAX_DURATION": 60,
    
    # 元素选择器（根据实际页面调整）
    "SELECTORS": {
        "buy_button": "//button[contains(text(), '购买') or contains(text(), '立即') or contains(@class, 'buy')]",
        "confirm_button": "//button[contains(text(), '确认') or contains(text(), '提交')]",
    },
}


class SafariSniper:
    """Safari 抢购器"""
    
    def __init__(self, config):
        self.config = config
        self.driver = None
        self.is_running = True
        
    def log(self, msg, level="INFO"):
        emoji = {"INFO": "ℹ️", "SUCCESS": "✅", "ERROR": "❌", "WARN": "⚠️"}.get(level, "ℹ️")
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] {emoji} {msg}")
        sys.stdout.flush()
    
    def setup_safari(self):
        """配置 Safari"""
        options = Options()
        options.add_argument("--automated")
        
        try:
            self.driver = webdriver.Safari(options=options)
            self.log("Safari 浏览器已启动")
            return True
        except Exception as e:
            self.log(f"Safari 启动失败：{e}", "ERROR")
            print("""
⚠️  Safari 自动化未启用！请按以下步骤操作：

1. 打开 Safari 浏览器
2. 点击菜单栏 "Safari 浏览器" -> "偏好设置"
3. 点击 "高级" 标签
4. 勾选底部的 "显示'开发'菜单"
5. 关闭偏好设置
6. 点击菜单栏 "开发" -> "允许自动化"
7. 重新运行脚本
            """)
            return False
    
    def wait_for_buy_time(self):
        """等待到抢购时间"""
        now = datetime.now()
        target = now.replace(hour=self.config["BUY_HOUR"], minute=self.config["BUY_MINUTE"], second=0, microsecond=0)
        
        if now >= target:
            target += timedelta(days=1)
            self.log("今天的抢购时间已过，等待明天...")
        
        wait_secs = (target - now).total_seconds()
        mins = int(wait_secs // 60)
        
        self.log(f"距离抢购时间 {self.config['BUY_HOUR']:02d}:{self.config['BUY_MINUTE']:02d} 还有 {mins} 分钟")
        self.log("请先在 Safari 中登录阿里百炼账号\n")
        
        while wait_secs > 0:
            time.sleep(min(60, wait_secs))
            wait_secs = (target - datetime.now()).total_seconds()
            if wait_secs > 0:
                mins = int(wait_secs // 60)
                secs = int(wait_secs % 60)
                print(f"\r⏰ 倒计时：{mins}分{secs}秒", end="", flush=True)
        
        print()
        self.log("⏰ 时间到！开始抢购监控！", "SUCCESS")
    
    def navigate_to_product(self):
        """导航到产品页面"""
        try:
            self.driver.get(self.config["PRODUCT_URL"])
            self.log(f"已访问：{self.config['PRODUCT_URL']}")
            self.log("请在浏览器中登录账号（如未登录）")
            
            # 等待 30 秒让用户登录
            for i in range(30):
                time.sleep(1)
                if "登录" not in self.driver.page_source or i > 25:
                    break
            
            self.log("继续...")
            
        except Exception as e:
            self.log(f"导航失败：{e}", "ERROR")
    
    def check_stock(self) -> bool:
        """检查库存状态"""
        try:
            # 刷新页面获取最新状态
            self.driver.refresh()
            time.sleep(2)
            
            page_source = self.driver.page_source.lower()
            
            # 检查售罄关键词
            sold_out = ["售罄", "缺货", "sold out", "unavailable", "补货中"]
            for kw in sold_out:
                if kw in page_source:
                    return False
            
            return True
            
        except Exception as e:
            self.log(f"检查失败：{e}", "ERROR")
            return False
    
    def try_buy(self):
        """尝试购买"""
        self.log("🚨 检测到有货！尝试自动下单...", "SUCCESS")
        
        # 播放提示音 + 系统通知
        print("\a")
        os.system('afplay /System/Library/Sounds/Glass.aiff 2>/dev/null')
        # Mac 系统通知
        os.system('osascript -e "display notification \"阿里云 Coding Plan 有货了！请立即查看订单！\" with title \"🚨 抢购提醒\" sound name \"Glass\""')
        
        # 保存截图
        try:
            screenshot_path = f"/tmp/alibaba_buy_{datetime.now().strftime('%H%M%S')}.png"
            self.driver.save_screenshot(screenshot_path)
            self.log(f"截图已保存：{screenshot_path}", "SUCCESS")
        except:
            pass
        
        try:
            # 查找购买按钮
            buy_btn = self.driver.find_element(By.XPATH, self.config["SELECTORS"]["buy_button"])
            if buy_btn and buy_btn.is_enabled():
                self.log("点击购买按钮...")
                buy_btn.click()
                time.sleep(1)
            
            # 查找确认按钮
            confirm_btn = self.driver.find_element(By.XPATH, self.config["SELECTORS"]["confirm_button"])
            if confirm_btn and confirm_btn.is_enabled():
                self.log("点击确认按钮...")
                confirm_btn.click()
            
            self.log("✅ 抢购操作完成！请检查订单状态", "SUCCESS")
            
        except Exception as e:
            self.log(f"自动下单失败：{e}", "WARN")
            self.log("👉 请手动下单！")
    
    def monitor(self):
        """开始监控"""
        start = datetime.now()
        max_end = start + timedelta(minutes=self.config["MAX_DURATION"])
        count = 0
        last_status = None
        
        self.log("=" * 50)
        self.log("阿里百炼 Coding Plan 抢购脚本 (Safari 版)")
        self.log(f"抢购时间：{self.config['BUY_HOUR']:02d}:{self.config['BUY_MINUTE']:02d}")
        self.log(f"最长运行：{self.config['MAX_DURATION']} 分钟")
        self.log("=" * 50)
        
        # 等待到抢购时间
        self.wait_for_buy_time()
        
        # 导航到产品页面
        self.navigate_to_product()
        
        # 开始监控
        self.log("开始监控库存...\n")
        
        while self.is_running and datetime.now() < max_end:
            count += 1
            
            try:
                status = self.check_stock()
                
                if status != last_status:
                    s = "✅ 有货" if status else "❌ 缺货"
                    self.log(f"第{count}次：{s}")
                    last_status = status
                
                if status:
                    self.try_buy()
                    # 抢购成功后可继续或退出
                    # break
            
            except Exception as e:
                self.log(f"监控异常：{e}", "ERROR")
            
            time.sleep(self.config["CHECK_INTERVAL"])
        
        self.stop()
    
    def stop(self):
        """停止并清理"""
        self.is_running = False
        self.log("=" * 50)
        self.log("脚本结束")
        
        if self.driver:
            self.log("浏览器将在 5 秒后关闭...")
            time.sleep(5)
            self.driver.quit()


def main():
    print("""
    ╔══════════════════════════════════════════════════╗
    ║   阿里百炼 Coding Plan 抢购脚本 (Safari 版)        ║
    ║   抢购时间：每天 09:30                            ║
    ╚══════════════════════════════════════════════════╝
    """)
    
    sniper = SafariSniper(CONFIG)
    
    # 设置 Safari
    if not sniper.setup_safari():
        return
    
    try:
        # 开始监控
        sniper.monitor()
    except KeyboardInterrupt:
        print("\n用户中断")
        sniper.stop()
    except Exception as e:
        sniper.log(f"运行错误：{e}", "ERROR")
        sniper.stop()


if __name__ == "__main__":
    main()
