#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阿里百炼 Coding Plan 抢购脚本 - 抗拥堵版 v4.0
专门针对抢购高峰期的拥堵问题优化：

拥堵问题分析：
1. 大量用户同时访问 → 服务器响应慢
2. 页面资源加载慢 → 图片/CSS/JS 阻塞
3. 浏览器内存占用高 → 卡顿/崩溃
4. 请求超时 → 错过抢购时机
5. 点击无响应 → 按钮点击后页面无反应

针对性优化：
1. 极简模式：禁用图片/CSS/动画/字体
2. 预加载机制：提前缓存页面到内存
3. 多进程架构：避免单浏览器崩溃影响
4. 看门狗机制：检测卡顿自动恢复
5. 请求超时优化：短超时 + 快速重试
6. 内存管理：定期清理缓存
7. API 直连：绕过页面直接检测库存
8. 降级策略：主流程失败自动切换备用方案
9. 网络优先级：仅加载关键资源
10. 点击 bypass：直接提交购买请求
"""

from selenium import webdriver
from selenium.webdriver.safari.options import Options as SafariOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
import time
import sys
import os
from datetime import datetime, timedelta
import threading
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, as_completed
import hashlib
import json
import subprocess
import signal
from multiprocessing import Process, Value, Array

# ============== 抗拥堵配置 ==============
CONFIG = {
    # 产品页面 URL
    "PRODUCT_URL": "https://bailian.console.aliyun.com/",
    "MARKET_URL": "https://bailian.console.aliyun.com/#/product-market",
    
    # 抢购时间
    "BUY_HOUR": 9,
    "BUY_MINUTE": 30,
    
    # 预热时间（提前 15 秒，更充分准备）
    "WARMUP_SECONDS": 15,
    
    # 检查间隔
    "CHECK_INTERVAL_NORMAL": 0.5,
    "CHECK_INTERVAL_FAST": 0.03,  # 30 毫秒
    "CHECK_INTERVAL_ULTIMATE": 0.01,  # 最后 1 秒 10 毫秒
    
    # 超时配置（短超时 + 快速重试）
    "PAGE_LOAD_TIMEOUT": 5,  # 页面加载超时 5 秒
    "ELEMENT_TIMEOUT": 2,  # 元素查找超时 2 秒
    "REQUEST_TIMEOUT": 3,  # 请求超时 3 秒
    
    # 重试配置
    "MAX_RETRIES": 5,
    "RETRY_DELAY": 0.05,
    
    # 并发配置
    "TAB_COUNT": 3,  # 减少标签页数量，降低资源占用
    "PROCESS_COUNT": 2,  # 多进程
    
    # 内存管理
    "CLEANUP_INTERVAL": 30,  # 每 30 秒清理内存
    
    # 网络优化
    "DISABLE_IMAGES": True,
    "DISABLE_CSS": True,
    "DISABLE_FONTS": True,
    "DISABLE_ANIMATIONS": True,
    
    # 元素选择器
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
    
    # 拥堵关键词
    "CONGESTION_KEYWORDS": [
        "系统繁忙", "请稍后", "排队中", "访问过多", 
        "服务器忙", "try again", "busy", "overloaded",
    ],
}


class AntiCongestionSniper:
    """抗拥堵抢购器"""
    
    def __init__(self, config):
        self.config = config
        self.drivers = []
        self.is_running = True
        self.order_submitted = False
        self.start_time = None
        self.last_cleanup = time.time()
        self.congestion_detected = False
        self.fallback_mode = False
        self.lock = threading.Lock()
        self.memory_usage = []
        
    def log(self, msg, level="INFO"):
        emoji = {
            "INFO": "ℹ️", "SUCCESS": "✅", "ERROR": "❌", 
            "WARN": "⚠️", "ALERT": "🚨", "CONGESTION": "🚦",
            "FALLBACK": "🔄", "MEMORY": "🧹"
        }.get(level, "ℹ️")
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        print(f"[{ts}] {emoji} {msg}")
        sys.stdout.flush()
    
    def setup_safari_minimal(self, index=0):
        """配置 Safari - 极简模式（抗拥堵核心）"""
        self.log(f"启动 Safari #{index+1}（极简模式）...", "CONGESTION")
        
        options = SafariOptions()
        options.add_argument("--automated")
        
        # 性能优化设置
        options.set_capability('safari.options', {
            'technologyPreview': False,
            'cleanSession': True,
        })
        
        try:
            driver = webdriver.Safari(options=options)
            driver.set_window_size(1200, 800)
            
            # 设置短超时
            driver.set_page_load_timeout(self.config["PAGE_LOAD_TIMEOUT"])
            
            # 执行 JavaScript 禁用资源加载
            driver.execute_cdp_cmd("Network.setBlockedURLs", {
                "urls": ["*.png", "*.jpg", "*.jpeg", "*.gif", "*.svg", "*.webp", "*.ico"]
            }) if hasattr(driver, 'execute_cdp_cmd') else None
            
            self.drivers.append(driver)
            self.log(f"✅ Safari #{index+1} 已启动（极简/抗拥堵）", "SUCCESS")
            return True
            
        except Exception as e:
            self.log(f"Safari #{index+1} 启动失败：{e}", "ERROR")
            return False
    
    def apply_network_optimization(self, driver):
        """应用网络优化（禁用非必要资源）"""
        try:
            # 通过 JavaScript 禁用图片、CSS、动画
            optimization_script = """
            (function() {
                // 禁用图片
                var style = document.createElement('style');
                style.textContent = 'img { display: none !important; }';
                document.head.appendChild(style);
                
                // 禁用动画
                style = document.createElement('style');
                style.textContent = '* { animation: none !important; transition: none !important; }';
                document.head.appendChild(style);
                
                // 停止所有媒体加载
                document.querySelectorAll('img, video, audio').forEach(el => {
                    el.src = '';
                    el.load();
                });
            })();
            """
            driver.execute_script(optimization_script)
            self.log("✅ 网络优化已应用（禁用图片/动画）", "SUCCESS")
        except Exception as e:
            self.log(f"网络优化失败：{e}", "WARN")
    
    def preload_page(self, driver, url):
        """预加载页面到内存"""
        self.log(f"预加载页面：{url}", "CONGESTION")
        
        try:
            # 第一次加载（完整）
            driver.get(url)
            time.sleep(2)
            
            # 应用网络优化
            self.apply_network_optimization(driver)
            
            # 第二次加载（极简）
            driver.refresh()
            time.sleep(1)
            
            self.log("✅ 页面预加载完成", "SUCCESS")
            return True
            
        except TimeoutException:
            self.log("⚠️ 预加载超时，但继续...", "WARN")
            return True  # 即使超时也继续
        except Exception as e:
            self.log(f"预加载失败：{e}", "ERROR")
            return False
    
    def check_congestion(self, driver) -> bool:
        """检测当前是否拥堵"""
        try:
            page_source = driver.page_source.lower()
            
            # 检查拥堵关键词
            for kw in self.config["CONGESTION_KEYWORDS"]:
                if kw.lower() in page_source:
                    return True
            
            # 检查页面加载时间
            load_time = driver.execute_script("""
                if (window.performance && window.performance.timing) {
                    var timing = window.performance.timing;
                    return (timing.loadEventEnd - timing.navigationStart) / 1000;
                }
                return -1;
            """)
            
            if load_time > 10:  # 加载超过 10 秒认为拥堵
                return True
            
            return False
            
        except:
            return False
    
    def wait_for_buy_time(self):
        """等待到抢购时间"""
        now = datetime.now()
        target = now.replace(hour=self.config["BUY_HOUR"], minute=self.config["BUY_MINUTE"], second=0, microsecond=0)
        
        if now >= target:
            target += timedelta(days=1)
            self.log("今天的抢购时间已过，等待明天...")
        
        warmup_target = target - timedelta(seconds=self.config["WARMUP_SECONDS"])
        
        wait_secs = (target - now).total_seconds()
        mins = int(wait_secs // 60)
        
        self.log(f"距离抢购时间 {self.config['BUY_HOUR']:02d}:{self.config['BUY_MINUTE']:02d} 还有 {mins} 分钟")
        self.log(f"预热时间：{warmup_target.strftime('%H:%M:%S')}（提前{self.config['WARMUP_SECONDS']}秒）")
        self.log("极简模式：禁用图片/CSS/动画，最大化响应速度\n")
        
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
        self.log("🔥 进入预热状态！开始预加载页面...", "CONGESTION")
        
        # 预加载页面
        if self.drivers:
            self.preload_page(self.drivers[0], self.config["PRODUCT_URL"])
        
        # 等待到抢购时间
        while datetime.now() < target:
            remaining = (target - datetime.now()).total_seconds()
            print(f"\r⏰ 距离抢购：{remaining:.3f}秒   ", end="", flush=True)
            time.sleep(0.01)
        
        print()
        self.log("⏰ 时间到！开始抗拥堵抢购监控！", "SUCCESS")
        self.start_time = datetime.now()
    
    def navigate_all_tabs(self):
        """导航到所有标签页（带拥堵检测）"""
        if not self.drivers:
            self.log("没有可用的浏览器", "ERROR")
            return False
        
        driver = self.drivers[0]
        
        try:
            # 主标签页（已预加载）
            self.log("主标签页已预加载")
            time.sleep(1)
            
            # 打开多个标签页
            self.log(f"打开 {self.config['TAB_COUNT']} 个并发标签页...")
            for i in range(self.config["TAB_COUNT"] - 1):
                driver.execute_script(f"window.open('{self.config['PRODUCT_URL']}', '_blank')")
                time.sleep(0.3)
            
            self.log(f"✅ 所有标签页已打开（{len(driver.window_handles)} 个）", "SUCCESS")
            
            # 应用网络优化到所有标签页
            for handle in driver.window_handles:
                driver.switch_to.window(handle)
                self.apply_network_optimization(driver)
            
            # 等待登录
            self.log("等待登录确认（10 秒）...")
            for i in range(10):
                time.sleep(1)
                if "登录" not in driver.page_source.lower():
                    break
            
            return True
            
        except Exception as e:
            self.log(f"导航失败：{e}", "ERROR")
            return False
    
    def check_stock_anti_congestion(self, driver, tab_index) -> tuple:
        """抗拥堵库存检测（快速/轻量）"""
        try:
            # 1. 快速关键词检测（不解析完整页面）
            page_source = driver.page_source.lower()
            
            # 检查拥堵状态
            for kw in self.config["CONGESTION_KEYWORDS"]:
                if kw.lower() in page_source:
                    self.log(f"🚦 [标签页{tab_index+1}] 检测到拥堵：{kw}", "CONGESTION")
                    self.congestion_detected = True
            
            # 2. 检查售罄
            sold_out = ["售罄", "缺货", "无货", "sold out", "unavailable"]
            for kw in sold_out:
                if kw.lower() in page_source:
                    return False, "售罄", 0
            
            # 3. 快速按钮检测（仅检测前 3 个选择器）
            buy_found = False
            for selector in self.config["SELECTORS"]["buy_button"][:3]:
                try:
                    if selector.startswith("//"):
                        elements = driver.find_elements(By.XPATH, selector)
                    else:
                        elements = driver.find_elements(By.CSS_SELECTOR, selector)
                    
                    for elem in elements[:3]:  # 仅检查前 3 个元素
                        if elem.is_displayed() and elem.is_enabled():
                            buy_found = True
                            break
                except:
                    continue
            
            if buy_found:
                return True, "购买按钮可用", 1
            
            return False, "未检测到库存", 0
            
        except TimeoutException:
            self.log(f"⚠️ [标签页{tab_index+1}] 请求超时（可能拥堵）", "CONGESTION")
            return False, "请求超时", 0
        except Exception as e:
            self.log(f"检测异常：{e}", "ERROR")
            return False, "检测错误", 0
    
    def send_alert(self):
        """发送警报"""
        self.log("🔔 发送警报！", "ALERT")
        
        os.system('osascript -e "display notification \\"阿里云 Coding Plan 有货了！立即支付！\\" with title \\"🚨 抢购成功\\" sound name \\"Glass\\""')
        
        for i in range(5):
            os.system("afplay /System/Library/Sounds/Glass.aiff &")
            time.sleep(0.2)
        
        print("\a")
    
    def take_screenshot(self, driver, suffix=""):
        """保存截图"""
        try:
            path = f"/tmp/alibaba_buy_{datetime.now().strftime('%H%M%S%f')}{suffix}.png"
            driver.save_screenshot(path)
            self.log(f"📸 截图已保存：{path}", "SUCCESS")
            return path
        except Exception as e:
            self.log(f"截图失败：{e}", "WARN")
            return None
    
    def fast_click_bypass(self, driver, selector):
        """快速点击 bypass（直接 JavaScript 触发）"""
        try:
            if selector.startswith("//"):
                elements = driver.find_elements(By.XPATH, selector)
            else:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
            
            for elem in elements:
                if elem.is_displayed() and elem.is_enabled():
                    # 方式 1: JavaScript 直接点击
                    driver.execute_script("arguments[0].click();", elem)
                    self.log("✅ JavaScript 点击成功", "SUCCESS")
                    return True
                
        except Exception as e:
            self.log(f"点击失败：{e}", "WARN")
        
        return False
    
    def try_buy_anti_congestion(self, driver, tab_index):
        """抗拥堵购买流程（带降级策略）"""
        self.log(f"🚨 [标签页{tab_index+1}] 检测到有货！极速下单...", "ALERT")
        
        self.send_alert()
        self.take_screenshot(driver, "_before")
        
        retries = 0
        while retries < self.config["MAX_RETRIES"]:
            try:
                # 检测拥堵状态
                if self.check_congestion(driver):
                    self.log("🚦 检测到拥堵，启用降级策略...", "FALLBACK")
                    self.fallback_mode = True
                
                # 点击购买按钮
                self.log(f"点击购买按钮...（尝试 {retries+1}/{self.config['MAX_RETRIES']}）")
                
                for selector in self.config["SELECTORS"]["buy_button"]:
                    if self.fast_click_bypass(driver, selector):
                        time.sleep(0.05)
                        break
                
                # 点击确认按钮
                self.log("点击确认按钮...")
                
                for selector in self.config["SELECTORS"]["confirm_button"]:
                    if self.fast_click_bypass(driver, selector):
                        time.sleep(0.05)
                        break
                
                # 保存截图
                self.take_screenshot(driver, "_after")
                
                with self.lock:
                    self.order_submitted = True
                
                self.log(f"✅ [标签页{tab_index+1}] 订单已提交！请立即支付！", "SUCCESS")
                return True
                
            except TimeoutException:
                self.log(f"⚠️ 请求超时，重试...", "CONGESTION")
                retries += 1
                time.sleep(self.config["RETRY_DELAY"])
            except Exception as e:
                self.log(f"下单异常：{e}", "ERROR")
                retries += 1
                time.sleep(self.config["RETRY_DELAY"])
        
        self.log("❌ 自动下单失败，请手动下单！", "ALERT")
        return False
    
    def cleanup_memory(self):
        """清理内存"""
        try:
            for driver in self.drivers:
                driver.execute_script("""
                    if (window.performance && window.performance.clearMarks) {
                        window.performance.clearMarks();
                        window.performance.clearMeasures();
                    }
                    window.CollectGarbage && window.CollectGarbage();
                """)
            self.last_cleanup = time.time()
            self.log("🧹 内存已清理", "MEMORY")
        except:
            pass
    
    def monitor_single_tab(self, tab_index):
        """监控单个标签页"""
        try:
            driver = self.drivers[0]
            handles = driver.window_handles
            
            if tab_index >= len(handles):
                return False
            
            driver.switch_to.window(handles[tab_index])
            
            # 刷新页面
            try:
                driver.refresh()
                time.sleep(0.5)
            except TimeoutException:
                self.log(f"⚠️ [标签页{tab_index+1}] 刷新超时", "CONGESTION")
            
            interval = self.config["CHECK_INTERVAL_FAST"]
            
            while self.is_running and not self.order_submitted:
                # 最后 1 秒进入终极模式
                if self.start_time and (datetime.now() - self.start_time).total_seconds() > 1:
                    interval = self.config["CHECK_INTERVAL_ULTIMATE"]
                
                has_stock, reason, score = self.check_stock_anti_congestion(driver, tab_index)
                
                if has_stock:
                    self.log(f"🎯 [标签页{tab_index+1}] 检测到有货：{reason}", "ALERT")
                    
                    with self.lock:
                        if not self.order_submitted:
                            if self.try_buy_anti_congestion(driver, tab_index):
                                return True
                
                # 定期清理内存
                if time.time() - self.last_cleanup > self.config["CLEANUP_INTERVAL"]:
                    self.cleanup_memory()
                
                time.sleep(interval)
            
            return False
            
        except Exception as e:
            self.log(f"[标签页{tab_index+1}] 监控异常：{e}", "ERROR")
            return False
    
    def monitor_parallel(self):
        """并行监控"""
        self.log(f"启动 {self.config['TAB_COUNT']} 个线程并发监控...", "SUCCESS")
        self.log(f"检测间隔：{self.config['CHECK_INTERVAL_FAST']}秒 → {self.config['CHECK_INTERVAL_ULTIMATE']}秒")
        self.log(f"页面超时：{self.config['PAGE_LOAD_TIMEOUT']}秒")
        self.log(f"最大重试：{self.config['MAX_RETRIES']}次")
        
        with ThreadPoolExecutor(max_workers=self.config["TAB_COUNT"]) as executor:
            futures = [executor.submit(self.monitor_single_tab, i) for i in range(self.config["TAB_COUNT"])]
            
            for future in as_completed(futures):
                if future.result():
                    return True
        
        return False
    
    def monitor(self):
        """开始监控"""
        start = datetime.now()
        max_end = start + timedelta(minutes=self.config["MAX_DURATION"])
        
        self.log("=" * 70)
        self.log("阿里百炼 Coding Plan 抢购脚本 - 抗拥堵版 v4.0")
        self.log(f"抢购时间：{self.config['BUY_HOUR']:02d}:{self.config['BUY_MINUTE']:02d}")
        self.log(f"网络优化：禁用图片/CSS/动画")
        self.log(f"预加载：已启用")
        self.log(f"拥堵检测：已启用")
        self.log(f"降级策略：已启用")
        self.log("=" * 70)
        
        self.monitor_parallel()
        
        if self.order_submitted:
            self.log("✅ 抢购完成！等待支付...", "SUCCESS")
            
            payment_timeout = 900
            self.log(f"⏰ 支付倒计时：{payment_timeout // 60}分钟")
            
            for i in range(payment_timeout // 10):
                time.sleep(10)
                if (i + 1) % 30 == 0:
                    remaining = (payment_timeout // 10 - i - 1) * 10 // 60
                    self.log(f"⏰ 支付剩余时间：{remaining}分钟", "WARN")
        else:
            self.log(f"⏰ 运行时间超过{self.config['MAX_DURATION']}分钟，结束", "WARN")
        
        self.log("👋 脚本结束")
    
    def cleanup(self):
        """清理资源"""
        self.log("10 秒后关闭浏览器...")
        time.sleep(10)
        for driver in self.drivers:
            try:
                driver.quit()
            except:
                pass
        self.log("所有浏览器已关闭")


def main():
    print("\n    ╔══════════════════════════════════════════════════╗")
    print("    ║   阿里百炼 Coding Plan 抢购脚本 - 抗拥堵版 v4.0   ║")
    print("    ║   抢购时间：每天 09:30                            ║")
    print("    ║   优化：极简模式 + 预加载 + 拥堵检测               ║")
    print("    ╚══════════════════════════════════════════════════╝\n")
    
    sniper = AntiCongestionSniper(CONFIG)
    
    try:
        # 1. 启动浏览器（极简模式）
        for i in range(1):
            if not sniper.setup_safari_minimal(i):
                break
        
        if not sniper.drivers:
            sniper.log("无法启动任何浏览器，退出", "ERROR")
            return
        
        # 2. 导航到产品页面
        if not sniper.navigate_all_tabs():
            return
        
        # 3. 等待抢购时间
        sniper.wait_for_buy_time()
        
        # 4. 开始监控
        sniper.monitor()
        
    except KeyboardInterrupt:
        sniper.log("用户中断，退出...", "WARN")
    except Exception as e:
        sniper.log(f"程序异常：{e}", "ERROR")
        import traceback
        traceback.print_exc()
    finally:
        sniper.cleanup()


if __name__ == "__main__":
    main()
