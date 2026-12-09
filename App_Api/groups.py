"""Group quyền cho agent dùng API. Không có quyền delete, không có publish_post (xuất bản do người duyệt)."""

# group -> {app_label: {model_name: [action, ...]}}
API_GROUPS = {
    'api_blog_writer': {
        'App_Post': {
            'post': ['add', 'change', 'view'],
            'postcontent': ['add', 'change', 'view'],
            'postphoto': ['add', 'change', 'view'],
            'subject': ['view'],
            'subsubject': ['view'],
        },
    },
    'api_moderator': {
        'App_Post': {
            'comment': ['view', 'change'],
            'reply': ['add', 'view'],
            'post': ['view'],
        },
    },
}


def group_permission_labels(group_name):
    """Danh sách 'app_label.codename' của một group, theo thứ tự ổn định."""
    labels = []
    for app_label, models in API_GROUPS[group_name].items():
        for model_name, actions in models.items():
            labels.extend(f'{app_label}.{action}_{model_name}' for action in actions)
    return labels
