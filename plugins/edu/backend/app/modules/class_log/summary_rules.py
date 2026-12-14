"""访谈总结的纯规则；身份程序标识不替代登录角色或接口授权。"""
import hashlib
import json

ROLE_LABELS = {"student": "学生", "homeroom_teacher": "班主任", "teacher": "任课教师",
    "guardian": "监护人", "counselor": "心理辅导人员", "school_staff": "学校工作人员"}


from .schemas import INTERVIEW_TYPES

def source_hash(log, recordings):
    data = ["interview-v2", str(log.id), str(log.org_id), str(log.class_id), str(log.student_id), str(log.date),
        log.log_type, log.title, log.content,
        sorted((str(r.id), r.version_no, r.status_code, r.is_reviewed) for r in recordings)]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def eligibility(log, recordings, segments):
    if log.log_type not in INTERVIEW_TYPES or not log.student_id:
        return "not_applicable", "仅关联具体学生的访谈参与画像"
    if recordings:
        if any(r.status_code != "succeeded" or not segments.get(r.id) for r in recordings):
            return "waiting_review", "请先完成全部录音转写"
        roles, two_speakers = set(), False
        for recording in recordings:
            speakers = {}
            for segment in segments[recording.id]:
                role = getattr(segment, "speaker_role_key", "")
                if role not in ROLE_LABELS:
                    return "waiting_identity", "请为实际发言人选择身份，至少明确两名发言人的身份后才能 AI 总结"
                if segment.speaker_key in speakers and speakers[segment.speaker_key] != role:
                    return "waiting_identity", "同一发言人的身份须保持一致，请重新标注"
                speakers[segment.speaker_key] = role
                roles.add(role)
            two_speakers |= len(speakers) >= 2
        if not two_speakers and len(roles) < 2:
            return "waiting_identity", "至少明确两名实际发言人的身份后才能 AI 总结；不要虚构发言人"
    else:
        return ("manual", "") if log.content.strip() else ("waiting_review", "请填写并保存访谈总结，或上传录音后转写并标注身份")
    return "pending", ""


def protected_text(text, names):
    return text


def evidence(log, recordings, segments):
    names = [log.student_name, log.teacher]
    names += [s.speaker_label for group in segments.values() for s in group
        if not s.speaker_label.startswith(("说话人", "新增说话人"))]
    result = {"记录日期": log.date.isoformat(), "教师保存的访谈记录": protected_text(log.content, names), "转写记录": []}
    for index, recording in enumerate(recordings):
        speakers = {}
        for segment in segments[recording.id]:
            speakers.setdefault(segment.speaker_key, len(speakers) + 1)
            result["转写记录"].append({"录音序号": index + 1, "发言人": speakers[segment.speaker_key],
                "身份": ROLE_LABELS[segment.speaker_role_key], "文字已校对": recording.is_reviewed, "内容": protected_text(segment.text, names)})
    if len(json.dumps(result, ensure_ascii=False)) > 60000:
        return None
    return result
