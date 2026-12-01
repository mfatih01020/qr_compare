import time
import json
import logging
import threading
from typing import Any, Callable, Dict, Optional
from queue import Queue, Empty
from repositories.sync_repository import SyncRepository

logger = logging.getLogger('qr_compare.dealer_queue')

class SyncJob:
    """Tekil bir senkronizasyon iş nesnesi."""
    def __init__(self, bayi_kodu: str, is_turu: str, payload: Dict[str, Any], execute_fn: Callable[..., Any], max_retries: int = 4):
        self.bayi_kodu = bayi_kodu
        self.is_turu = is_turu
        self.payload = payload
        self.execute_fn = execute_fn
        self.max_retries = max_retries
        self.retry_count = 0
        self.created_at = time.time()
        self.next_run_at = time.time()

    def get_backoff_delay(self) -> float:
        """Exponential Backoff: 1. deneme 2s, 2. deneme 4s, 3. deneme 8s, 4. deneme 16s..."""
        return float(2 ** (self.retry_count + 1))

class DealerQueueManager:
    """
    Bayi Bazlı Senkronizasyon Kuyruk ve İş Yönetim Motoru.
    Her bayi için izole edilmiş iş kuyruğu sağlar, kilit beklemesini önler,
    Exponential Backoff ve Dead-Letter Queue (DLQ) yönetir.
    """
    _instance: Optional['DealerQueueManager'] = None
    _lock = threading.Lock()

    def __init__(self, sync_repo: Optional[SyncRepository] = None):
        self.sync_repo = sync_repo or SyncRepository()
        self.queues: Dict[str, Queue] = {}
        self.active_workers: Dict[str, threading.Thread] = {}
        self._queues_lock = threading.Lock()
        self._is_running = True

    @classmethod
    def get_instance(cls) -> 'DealerQueueManager':
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _get_dealer_queue(self, bayi_kodu: str) -> Queue:
        with self._queues_lock:
            if bayi_kodu not in self.queues:
                self.queues[bayi_kodu] = Queue()
                # Bu bayi için adanmış işçi iş parçacığını başlat
                t = threading.Thread(target=self._dealer_worker_loop, args=(bayi_kodu,), daemon=True, name=f"SyncWorker-{bayi_kodu}")
                self.active_workers[bayi_kodu] = t
                t.start()
            return self.queues[bayi_kodu]

    def enqueue_job(self, bayi_kodu: str, is_turu: str, payload: Dict[str, Any], execute_fn: Callable[..., Any], max_retries: int = 4):
        """Bir senkron işini ilgili bayinin kuyruğuna ekler."""
        job = SyncJob(bayi_kodu, is_turu, payload, execute_fn, max_retries)
        q = self._get_dealer_queue(bayi_kodu)
        q.put(job)
        logger.debug(f"İş kuyruğa alındı: Bayi={bayi_kodu}, Tür={is_turu}, Kuyruk boyutu={q.qsize()}")

    def _dealer_worker_loop(self, bayi_kodu: str):
        """Her bayiye özel izole edilmiş iş kuyruğu tüketici döngüsü."""
        logger.info(f"Bayi iş kuyruğu işçisi başlatıldı: {bayi_kodu}")
        q = self.queues[bayi_kodu]

        while self._is_running:
            try:
                job: SyncJob = q.get(timeout=3.0)
            except Empty:
                continue

            # Exponential backoff gecikmesi gerekiyorsa bekle
            now = time.time()
            if job.next_run_at > now:
                time.sleep(job.next_run_at - now)

            t_start = time.perf_counter()
            try:
                # İşi çalıştır
                job.execute_fn(job.payload)
                elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
                # NEDEN: Metrik yazımı hatası, başarıyla biten işin tekrar çalıştırılıp çift kayıt üretmesine yol açmamalı.
                try:
                    self.sync_repo.record_sync_success(bayi_kodu, gecikme_ms=elapsed_ms, bekleyen_kayit=q.qsize())
                except Exception as exc_metric:
                    logger.warning("Sync metriği yazılamadı (iş başarılı sayıldı): Bayi=%s, Hata=%s", bayi_kodu, exc_metric)
                logger.debug(f"İş başarıyla tamamlandı: Bayi={bayi_kodu}, Tür={job.is_turu}, Süre={elapsed_ms}ms")
            except Exception as e:
                elapsed_ms = round((time.perf_counter() - t_start) * 1000, 2)
                job.retry_count += 1
                err_str = str(e)
                logger.warning(f"Senkron işi başarısız ({job.retry_count}/{job.max_retries}): Bayi={bayi_kodu}, Hata={err_str}")

                if job.retry_count <= job.max_retries:
                    # Exponential Backoff ile yeniden planla
                    backoff = job.get_backoff_delay()
                    job.next_run_at = time.time() + backoff
                    logger.info(f"İş {backoff} saniye sonra yeniden denenecek: Bayi={bayi_kodu}")
                    q.put(job)
                else:
                    # Maksimum deneme aşıldı -> Dead-Letter Queue'ya aktar!
                    logger.error(f"İş {job.max_retries} denemede de çözülemedi! DLQ'ya aktarılıyor: Bayi={bayi_kodu}")
                    try:
                        payload_json = json.dumps(job.payload, default=str)
                        self.sync_repo.add_to_dlq(bayi_kodu, job.is_turu, payload_json, err_str, job.retry_count)
                        self.sync_repo.record_sync_failure(bayi_kodu, err_str, bekleyen_kayit=q.qsize())
                    except Exception as exc_dlq:
                        logger.error("Failed to add job to DLQ or record sync failure for dealer %s: %s", bayi_kodu, exc_dlq, exc_info=True)
            finally:
                q.task_done()
