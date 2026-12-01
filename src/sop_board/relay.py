"""启动的会话的日志转写进程：从标准输入读会话输出，遮蔽后写进启动日志。

它随会话存活，不经守护进程，所以 sop-board restart 换守护进程时会话照常运行。
写入前流式遮蔽：项目遮蔽清单里各凭据变量的取值（转写进程与会话共用守护进程注入的环境变量），
以及 config.yaml 里保存的共享库密码。读不出遮蔽清单时不写会话输出，只记一行原因。
"""
import argparse
from pathlib import Path
import signal
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m sop_board.relay')
    parser.add_argument('--data', required=True, help='项目数据目录')
    parser.add_argument('--log', required=True, help='启动日志')
    args = parser.parse_args(argv)
    # 会话结束（写端全部关闭）时读到文件尾再退出；终端的中断信号不应截断日志。
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    from . import config
    from .redaction import StreamRedactor
    source = sys.stdin.buffer
    try:
        # 读取项目配置会登记已保存的共享库密码；遮蔽清单里各凭据变量的取值取自本进程的环境变量。
        secrets = config.Project(Path(args.data)).credential_values()
    except Exception as error:  # noqa: BLE001 - 遮蔽清单读不出时不保存会话输出，读完管道免得会话写阻塞
        with open(args.log, 'wb') as output:
            output.write(f'sop-board：遮蔽清单读取失败（{type(error).__name__}），未保存会话输出\n'.encode())
        while source.read1(65536):
            pass
        return 0
    redactor = StreamRedactor(secrets)
    with open(args.log, 'wb') as output:
        while True:
            chunk = source.read1(65536)
            output.write(redactor.feed(chunk, final=not chunk))
            output.flush()
            if not chunk:
                break
    return 0


if __name__ == '__main__':
    sys.exit(main())
