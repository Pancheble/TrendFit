// 토스페이먼츠 결제위젯. 결제 수단과 약관은 토스가 그리고, 우리는 자리와 금액만 준다
export interface Widgets {
  setAmount(amount: { currency: "KRW"; value: number }): Promise<void>;
  renderPaymentMethods(to: { selector: string }): Promise<unknown>;
  renderAgreement(to: { selector: string }): Promise<unknown>;
  requestPayment(order: {
    orderId: string;
    orderName: string;
    successUrl: string;
    failUrl: string;
  }): Promise<void>;
}

interface TossPayments {
  (clientKey: string): {
    widgets(options: { customerKey: string }): Widgets;
  };
  ANONYMOUS: string;
}

declare global {
  interface Window {
    TossPayments?: TossPayments;
  }
}

let loading: Promise<void> | undefined;

function load(): Promise<void> {
  if (window.TossPayments) return Promise.resolve();
  loading ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://js.tosspayments.com/v2/standard";
    script.onload = () => resolve();
    script.onerror = () => {
      script.remove();
      loading = undefined; // 다시 누르면 새로 받는다
      reject(new Error("결제창을 불러오지 못했어요"));
    };
    document.head.append(script);
  });
  return loading;
}

/** 회원을 알아볼 값은 토스에 보내지 않는다(ANONYMOUS). */
export async function openWidgets(clientKey: string): Promise<Widgets> {
  await load();
  const toss = window.TossPayments!;
  return toss(clientKey).widgets({ customerKey: toss.ANONYMOUS });
}
