// Every user-facing string of the web app. Keep keys stable so an English file can be added next to it.
export const messages = {
  app: {
    title: 'UML Collab',
    loading: 'Đang tải…',
    home: 'Danh sách dự án sẽ có khi hoàn thành phần đăng nhập và dự án.',
    notFound: 'Không tìm thấy trang.',
    unexpectedError: 'Đã xảy ra lỗi không mong muốn.',
    backHome: 'Về trang chủ',
  },
  playground: {
    title: 'Sân thử editor (dữ liệu chỉ nằm trong tab trình duyệt này)',
  },
  diagram: {
    defaultUseCaseName: 'Use Case',
    defaultClassName: 'Class',
    tabs: 'Các sơ đồ',
    emptyCanvas: 'Sơ đồ trống — mở một file mẫu để xem.',
    openSample: 'Mở file mẫu',
    openSampleHint: 'Chọn file sample_*.json (có cả sơ đồ Use Case và Class)',
    autoLayout: 'Tự động sắp xếp',
    undo: 'Hoàn tác',
    redo: 'Làm lại',
    secondaryActor: '«secondary»',
    sampleOpened: (name: string) => `Đã mở ${name}`,
    invalidJson: 'File không phải JSON hợp lệ.',
    notASample: 'File phải có cả "usecase" và "class" như các file sample_*.json.',
    invalidDiagram: (diagram: string, detail: string) => `Sơ đồ ${diagram} không hợp lệ: ${detail}`,
    layoutFailed: 'Không sắp xếp được sơ đồ.',
  },
} as const
