# -*- coding: utf-8 -*-
import os
import re
import sys
import time
import json

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    
from DrissionPage import ChromiumPage, ChromiumOptions


class BooktokiCrawler:
    def __init__(self, novel_url: str, output_dir: str = "output_booktoki"):
        self.novel_url = novel_url
        self.output_dir = output_dir
        self.chapter_links = []
        self.page = None
        os.makedirs(output_dir, exist_ok=True)
        
    def init_browser(self):
        """初始化浏览器"""
        co = ChromiumOptions()
        co.set_argument('--disable-blink-features=AutomationControlled')
        co.set_argument('--no-sandbox')
        co.set_argument('--disable-dev-shm-usage')
        self.page = ChromiumPage(co)
        
    def wait_for_cloudflare(self, timeout: int = 60):
        """等待Cloudflare验证通过"""
        print("等待Cloudflare验证...")
        print("如果需要人工验证，请在浏览器中完成验证")
        start = time.time()
        while time.time() - start < timeout:
            title = self.page.title
            if "Just a moment" not in title and "Checking" not in title:
                print("Cloudflare验证通过!")
                return True
            time.sleep(1)
        return False
    
    def handle_captcha(self, timeout: int = 120):
        """处理验证码"""
        if "captcha" in self.page.url.lower() or "캡챠" in self.page.title:
            print("\n检测到验证码页面!")
            print("请在浏览器中手动完成验证码...")
            print(f"等待最多 {timeout} 秒")
            
            start = time.time()
            while time.time() - start < timeout:
                if "captcha" not in self.page.url.lower() and "캡챠" not in self.page.title:
                    print("验证码验证通过!")
                    time.sleep(1)
                    return True
                time.sleep(1)
                
            print("验证码超时")
            return False
        return True
    
    def get_chapter_list(self) -> list:
        """获取章节列表"""
        print(f"访问小说主页: {self.novel_url}")
        self.page.get(self.novel_url)
        
        if not self.wait_for_cloudflare():
            print("Cloudflare验证超时，请手动完成验证后按Enter继续...")
            input()
            
        time.sleep(2)
        
        chapters = []
        try:
            # 方法1: 查找form#serial-move下的列表
            form = self.page.ele('css:form#serial-move')
            if form:
                links = form.eles('tag:a')
                print(f"form#serial-move中找到 {len(links)} 个链接")
                for link in links:
                    href = link.attr('href')
                    title = link.text.strip()
                    if href and '/novel/' in href and '화' in title:
                        full_url = href if href.startswith('http') else f"https://booktoki469.com{href}"
                        chapters.append({'title': title, 'url': full_url})
                        
            # 方法2: 直接查找所有章节链接
            if not chapters:
                all_links = self.page.eles('tag:a')
                for link in all_links:
                    href = link.attr('href')
                    title = link.text.strip()
                    if href and '/novel/' in href and '화' in title and href != self.novel_url:
                        if re.search(r'/novel/\d{7,}', href):
                            full_url = href if href.startswith('http') else f"https://booktoki469.com{href}"
                            if full_url not in [c['url'] for c in chapters]:
                                chapters.append({'title': title, 'url': full_url})
                                
            # 方法3: 通过JavaScript获取
            if not chapters:
                script = """
                var links = document.querySelectorAll('form#serial-move a, .list-body a, .serial-list a');
                var result = [];
                links.forEach(function(a) {
                    if (a.href && a.href.includes('/novel/') && a.textContent.includes('화')) {
                        result.push({title: a.textContent.trim(), url: a.href});
                    }
                });
                return result;
                """
                js_chapters = self.page.run_js(script)
                if js_chapters:
                    chapters = js_chapters
                    
        except Exception as e:
            print(f"获取章节列表错误: {e}")
            
        # 去重并排序
        seen = set()
        unique_chapters = []
        for ch in chapters:
            if ch['url'] not in seen:
                seen.add(ch['url'])
                unique_chapters.append(ch)
                
        # 按话数排序
        def extract_num(title):
            match = re.search(r'(\d+)화', title)
            return int(match.group(1)) if match else 0
            
        unique_chapters.sort(key=lambda x: extract_num(x['title']))
        
        self.chapter_links = unique_chapters
        print(f"共获取 {len(unique_chapters)} 个章节")
        
        if unique_chapters:
            print(f"第1章: {unique_chapters[0]['title']}")
            if len(unique_chapters) > 1:
                print(f"最后1章: {unique_chapters[-1]['title']}")
                
        return unique_chapters
    
    def get_chapter_content(self, chapter_url: str) -> str:
        """获取章节正文"""
        self.page.get(chapter_url)
        time.sleep(1)
        
        # 处理Cloudflare
        if "Just a moment" in self.page.title:
            if not self.wait_for_cloudflare():
                input("请手动完成验证后按Enter继续...")
                
        # 处理验证码
        if not self.handle_captcha():
            return ""
                
        time.sleep(1)
        
        content = ""
        try:
            # 尝试多种选择器获取正文
            selectors = [
                'css:#novel_content',
                'css:.novel-content',
                'css:article .view-content',
                'css:.view-wrap .view-content',
                'css:div[class*="novel"]',
            ]
            
            content_ele = None
            for sel in selectors:
                content_ele = self.page.ele(sel)
                if content_ele:
                    break
                    
            if content_ele:
                content = content_ele.text
                content = self.clean_content(content)
            else:
                # 使用JavaScript获取
                script = """
                var content = document.querySelector('#novel_content, .novel-content, .view-content');
                return content ? content.innerText : '';
                """
                content = self.page.run_js(script)
                if content:
                    content = self.clean_content(content)
                    
        except Exception as e:
            print(f"获取内容错误: {e}")
            
        return content
    
    def clean_content(self, text: str) -> str:
        """清理文本内容"""
        if not text:
            return ""
        lines = text.split('\n')
        lines = [line.strip() for line in lines if line.strip()]
        return '\n\n'.join(lines)
    
    def save_chapter(self, chapter_num: int, title: str, content: str):
        """保存章节"""
        safe_title = re.sub(r'[\\/*?:"<>|]', '', title)[:50]
        filename = f"{chapter_num:04d}_{safe_title}.txt"
        filepath = os.path.join(self.output_dir, filename)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"# {title}\n\n")
            f.write(content)
            
        print(f"  保存: {filename}")
        
    def save_progress(self, current_idx: int):
        """保存进度"""
        progress_file = os.path.join(self.output_dir, "progress.json")
        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump({
                'current_index': current_idx,
                'total': len(self.chapter_links),
                'chapters': self.chapter_links
            }, f, ensure_ascii=False, indent=2)
            
    def load_progress(self) -> int:
        """加载进度"""
        progress_file = os.path.join(self.output_dir, "progress.json")
        if os.path.exists(progress_file):
            with open(progress_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                self.chapter_links = data.get('chapters', [])
                return data.get('current_index', 0)
        return 0
    
    def crawl_all(self, start_idx: int = 0, delay: float = 3.0):
        """爬取所有章节"""
        if not self.chapter_links:
            self.get_chapter_list()
            
        if not self.chapter_links:
            print("未找到章节，退出")
            return
            
        print(f"\n开始爬取，共 {len(self.chapter_links)} 章")
        print(f"从第 {start_idx + 1} 章开始")
        print(f"每章间隔 {delay} 秒\n")
        
        for i in range(start_idx, len(self.chapter_links)):
            chapter = self.chapter_links[i]
            print(f"[{i+1}/{len(self.chapter_links)}] {chapter['title']}")
            
            try:
                content = self.get_chapter_content(chapter['url'])
                if content:
                    self.save_chapter(i + 1, chapter['title'], content)
                else:
                    print(f"  警告: 未获取到内容")
                    
                self.save_progress(i + 1)
                time.sleep(delay)
                
            except KeyboardInterrupt:
                print("\n\n用户中断，保存进度...")
                self.save_progress(i)
                break
            except Exception as e:
                print(f"  错误: {e}")
                self.save_progress(i)
                time.sleep(delay * 2)
                
        print("\n爬取完成!")
        
    def close(self):
        """关闭浏览器"""
        if self.page:
            self.page.quit()


def main():
    novel_url = "NOVEL_HOMEPAGE_URL"
    
    print("="*50)
    print("Booktoki小说爬虫")
    print("="*50)
    print("\n注意事项:")
    print("1. 首次访问需要通过Cloudflare验证")
    print("2. 访问章节时可能需要完成验证码")
    print("3. 请在浏览器中手动完成这些验证")
    print("4. 按Ctrl+C可以安全中断，进度会自动保存")
    print("="*50)
    
    crawler = BooktokiCrawler(novel_url)
    
    try:
        crawler.init_browser()
        
        saved_idx = crawler.load_progress()
        if saved_idx > 0 and crawler.chapter_links:
            print(f"\n发现已保存进度: 第 {saved_idx} 章 / 共 {len(crawler.chapter_links)} 章")
            print("自动继续上次进度...")
            crawler.crawl_all(start_idx=saved_idx)
        else:
            crawler.crawl_all()
            
    except Exception as e:
        print(f"程序错误: {e}")
    finally:
        crawler.close()


if __name__ == "__main__":
    main()
