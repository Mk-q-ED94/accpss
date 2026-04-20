#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿里百炼 Coding Plan 抢购脚本 - 多标签多线程版 v5.1
优化方案：单浏览器 + 多标签页 + 多线程检测

原因：macOS Safari 不支持同时启动多个实例
解决方案：
- 1 个 Safari 浏览器
- 5 个独立标签页
- 5 个检测线程（每线程监控一个标签页）
- 共享点击锁（避免重复提交）
"""

from selenium import webdriver
from selenium.webdriver.safari.options import Options as SafariOptions
from selenium.webdriver.common.by import By
from selenium.common.exceptions import TimeoutException
import time
import sys
import os
from datetime import datetime, timedelta
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============== 配置 ==============
CONFIG = {
    "PRODUCT_URL": "https://bailian.console.aliyun.com/",
    "BUY_HOUR": 9,
    "BUY_MINUTE": 30,
    "WARMUP_SECONDS": 20,
    "CHECK_INTERVAL_FAST": 0.02,
    "CHECK_INTERVAL_ULTIMATE": 0.008,
    "TAB_COUNT": 5,
    "MAX_RETRIES": 5,
    "RETRY_DELAY": 0.03,
    "SELECTORS": {
        "buy_button": [
            "//button[contains(text(), '购买') or contains(text(), '立即') or contains(text(), '开通')]",
            "button[class*='buy']",
            ".buy-btn",
        ],
        "confirm_button": [
            "//button[contains(text(), '确认') or contains(text(), '提交') or contains(text(), '确定')]",
            "button[class*='confirm']",
            ".confirm-btn",
        ],
    },
}


class MultiTabSniper:
    """多标签多线程抢购器"""
    
    def __init__(self, config):
        self.config = config
        self.driver = None
        self.order_submitted = False
        self.order_lock = threading.Lock()
        self.alert_sent = False
        self.alert_lock = threading.Lock()
        self.start_time = None
        self.tab_handles = []
        
    def log(self, msg, level="INFO", tab_id=None):
        emoji = {
            "INFO": "ℹ️", "SUCCESS": "✅", "ERROR": "❌", 
            "WARN": "⚠️", "ALERT": "🚨", "TAB": "📑",
            "BROWSER": "🌐"
        }.get(level, "ℹ️")
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        tab_prefix = f"[标签{tab_id}] " if tab_id is not None else ""
        print(f"[{ts}] {tab_prefix}{emoji} {msg}")
        sys.stdout.flush()
    
    def setup_safari(self):
        """启动 Safari"""
        self.log("启动 Safari 浏览器...", "BROWSER")
        try:
            options = SafariOptions()
            options.add_argument("--automated")
            
            self.driver = webdriver.Safari(options=options)
            self.driver.set_window_size(1400, 900)
            self.driver.set_page_load_timeout(10)
            
            self.log("Safari 已启动", "SUCCESS")
            return True
        except Exception as e:
            self.log(f"Safari 启动失败：{e}", "ERROR")
            return False
    
    def open_tabs(self):
        """打开多个标签页"""
        self.log(f"打开 {self.config['TAB_COUNT']} 个标签页...", "TAB")
        
        # 主标签页
        self.driver.get(self.config["PRODUCT_URL"])
        time.sleep(2)
        
        # 打开其他标签页
        for i in range(self.config["TAB_COUNT"] - 1):
            self.driver.execute_script(f"window.open('{self.config['PRODUCT_URL']}', '_blank')")
            time.sleep(0.3)
        
        self.tab_handles = self.driver.window_handles
        self.log(f"✅ 已打开 {len(self.tab_handles)} 个标签页", "SUCCESS")
        
        # 应用网络优化到所有标签页
        for handle in self.tab_handles:
            self.driver.switch_to.window(handle)
            try:
                self.driver.execute_script("""
                    var style = document.createElement('style');
                    style.textContent = 'img { display: none !important; } * { animation: none !important; }';
                    document.head.appendChild(style);
                """)
            except:
                pass
        
        self.log("✅ 网络优化已应用到所有标签页", "SUCCESS")
        return True
    
    def wait_for_buy_time(self):
        """等待到抢购时间"""
        now = datetime.now()
        target = now.replace(hour=self.config["BUY_HOUR"], minute=self.config["BUY_MINUTE"], second=0, microsecond=0)
        
        if now >= target:
            target += timedelta(days=1)
        
        warmup_target = target - timedelta(seconds=self.config["WARMUP_SECONDS"])
        
        wait_secs = (target - now).total_seconds()
        mins = int(wait_secs // 60)
        
        self.log(f"距离抢购时间 {self.config['BUY_HOUR']:02d}:{self.config['BUY_MINUTE']:02d} 还有 {mins} 分钟")
        self.log(f"标签页数量：{self.config['TAB_COUNT']} 个独立检测点")
        self.log(f"检测间隔：{self.config['CHECK_INTERVAL_FAST']}秒 → {self.config['CHECK_INTERVAL_ULTIMATE']}秒\n")
        
        # 等待到预热时间
        while datetime.now() < warmup_target:
            remaining = (warmup_target - datetime.now()).total_seconds()
            if remaining > 60:
                mins = int(remaining // 60)
                secs = int(remaining % 60)
                print(f"\r⏰ 距离预热：{mins}分{secs}秒", end="", flush=True)
                time.sleep(1)
            else:
                print(f"\r⏰ 距离预热：{remaining:.1f}秒   ", end="", flush=True)
                time.sleep(0.1)
        
        print()
        self.log("🔥 进入预热状态！刷新所有标签页...", "ALERT")
        
        # 预热：刷新所有标签页
        for handle in self.tab_handles:
            self.driver.switch_to.window(handle)
            try:
                self.driver.refresh()
            except:
                pass
            time.sleep(0.2)
        
        # 等待到抢购时间
        while datetime.now() < target:
            remaining = (target - datetime.now()).total_seconds()
            print(f"\r⏰ 距离抢购：{remaining:.3f}秒   ", end="", flush=True)
            time.sleep(0.01)
        
        print()
        self.start_time = datetime.now()
        self.log("⏰ 时间到！开始多线程抢购！", "SUCCESS")
    
    def monitor_tab(self, tab_index):
        """监控单个标签页"""
        try:
            handle = self.tab_handles[tab_index]
            self.driver.switch_to.window(handle)
            
            self.log("开始监控...", "TAB")
            
            interval = self.config["CHECK_INTERVAL_FAST"]
            retries = 0
            check_count = 0
            
            while not self.order_submitted:
                # 超时检查
                if self.start_time and (datetime.now() - self.start_time).total_seconds() > 300:
                    return False
                
                # 最后 1 秒进入终极模式
                if self.start_time and (datetime.now() - self.start_time).total_seconds() > 1:
                    interval = self.config["CHECK_INTERVAL_ULTIMATE"]
                
                check_count += 1
                
                try:
                    # 定期刷新
                    if check_count % 50 == 0:
                        self.driver.refresh()
                        time.sleep(0.3)
                    
                    page_source = self.driver.page_source.lower()
                    
                    # 检查售罄
                    sold_out = ["售罄", "缺货", "无货", "sold out"]
                    is_sold_out = any(kw in page_source for kw in sold_out)
                    
                    # 检查购买按钮
                    buy_found = False
                    if not is_sold_out:
                        for selector in self.config["SELECTORS"]["buy_button"]:
                            try:
                                if selector.startswith("//"):
                                    elements = self.driver.find_elements(By.XPATH, selector)
                                else:
                                    elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                                
                                for elem in elements[:3]:
                                    if elem.is_displayed() and elem.is_enabled():
                                        buy_found = True
                                        break
                            except:
                                continue
                    
                    if buy_found:
                        self.log(f"🎯 检测到有货！（第{check_count}次检测）", "ALERT")
                        
                        # 尝试购买（线程安全）
                        if self.try_buy(tab_index):
                            self.log("✅ 抢购成功！", "SUCCESS")
                            return True
                        
                        retries += 1
                        if retries >= self.config["MAX_RETRIES"]:
                            self.log("重试次数用尽", "WARN")
                            return False
                        
                        time.sleep(self.config["RETRY_DELAY"])
                
                except TimeoutException:
                    try:
                        self.driver.refresh()
                    except:
                        pass
                    time.sleep(0.2)
                except Exception as e:
                    time.sleep(interval)
                
                time.sleep(interval)
            
            return False
            
        except Exception as e:
            self.log(f"监控异常：{e}", "ERROR")
            return False
    
    def try_buy(self, tab_index):
        """尝试购买（线程安全）"""
        with self.order_lock:
            if self.order_submitted:
                return False
            
            try:
                # 点击购买按钮
                for selector in self.config["SELECTORS"]["buy_button"]:
                    try:
                        if selector.startswith("//"):
                            elements = self.driver.find_elements(By.XPATH, selector)
                        else:
                            elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                        
                        for elem in elements:
                            if elem.is_displayed() and elem.is_enabled():
                                self.driver.execute_script("arguments[0].click();", elem)
                                self.log("点击购买按钮", "TAB")
                                time.sleep(0.05)
                                break
                    except:
                        continue
                
                # 点击确认按钮
                for selector in self.config["SELECTORS"]["confirm_button"]:
                    try:
                        if selector.startswith("//"):
                            elements = self.driver.find_elements(By.XPATH, selector)
                        else:
                            elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                        
                        for elem in elements:
                            if elem.is_displayed() and elem.is_enabled():
                                self.driver.execute_script("arguments[0].click();", elem)
                                self.log("点击确认按钮", "TAB")
                                time.sleep(0.05)
                                
                                self.order_submitted = True
                                self.send_alert()
                                self.take_screenshot(tab_index)
                                
                                return True
                    except:
                        continue
                
                return False
                
            except Exception as e:
                self.log(f"购买失败：{e}", "ERROR")
                return False
    
    def send_alert(self):
        """发送警报（线程安全，仅一次）"""
        with self.alert_lock:
            if self.alert_sent:
                return
            self.alert_sent = True
        
        self.log("🔔 发送警报！", "ALERT")
        
        os.system('osascript -e "display notification \\"阿里云 Coding Plan 有货了！立即支付！\\" with title \\"🚨 抢购成功\\" sound name \\"Glass\\""')
        
        for i in range(10):
            os.system("afplay /System/Library/Sounds/Glass.aiff &")
            time.sleep(0.15)
        
        print("\a")
    
    def take_screenshot(self, tab_index):
        """保存截图"""
        try:
            path = f"/tmp/alibaba_buy_tab{tab_index}_{datetime.now().strftime('%H%M%S%f')}.png"
            self.driver.save_screenshot(path)
            self.log(f"📸 截图已保存：{path}", "SUCCESS")
        except:
            pass
    
    def run(self):
        """运行抢购"""
        print("\n    ╔══════════════════════════════════════════════════╗")
        print("    ║   阿里百炼 Coding Plan 抢购脚本 - 多标签多线程版 v5.1║")
        print("    ║   抢购时间：每天 09:30                            ║")
        print("    ║   特性：5 标签页独立检测 + 20ms 响应                ║")
        print("    ╚══════════════════════════════════════════════════╝\n")
        
        # 1. 启动浏览器
        if not self.setup_safari():
            return
        
        # 2. 打开标签页
        if not self.open_tabs():
            return
        
        # 3. 等待抢购时间
        self.wait_for_buy_time()
        
        # 4. 启动多线程监控
        self.log(f"启动 {self.config['TAB_COUNT']} 个检测线程...", "TAB")
        
        with ThreadPoolExecutor(max_workers=self.config["TAB_COUNT"]) as executor:
            futures = {executor.submit(self.monitor_tab, i): i for i in range(self.config["TAB_COUNT"])}
            
            for future in as_completed(futures):
                tab_id = futures[future]
                try:
                    if future.result():
                        self.log(f"✅ 标签{tab_id}抢购成功！", "SUCCESS")
                        break
                except Exception as e:
                    self.log(f"标签{tab_id}异常：{e}", "ERROR")
        
        # 5. 等待支付
        if self.order_submitted:
            self.log("✅ 订单已提交！等待支付...", "SUCCESS")
            
            payment_timeout = 900
            self.log(f"⏰ 支付倒计时：{payment_timeout // 60}分钟")
            
            for i in range(payment_timeout // 10):
                time.sleep(10)
                if (i + 1) % 30 == 0:
                    remaining = (payment_timeout // 10 - i - 1) * 10 // 60
                    self.log(f"⏰ 支付剩余时间：{remaining}分钟", "WARN")
        else:
            self.log("⏰ 抢购时间结束，未成功", "WARN")
        
        self.log("👋 脚本结束")
    
    def cleanup(self):
        """清理资源"""
        self.log("10 秒后关闭浏览器...")
        time.sleep(10)
        if self.driver:
            try:
                self.driver.quit()
            except:
                pass
        self.log("浏览器已关闭")


def main():
    sniper = MultiTabSniper(CONFIG)
    
    try:
        sniper.run()
    except KeyboardInterrupt:
        print("\n用户中断，退出...")
    except Exception as e:
        print(f"程序异常：{e}")
        import traceback
        traceback.print_exc()
    finally:
        sniper.cleanup()


if __name__ == "__main__":
    main()
